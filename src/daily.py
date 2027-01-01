"""Daily OpenCV job. Run from the project root, after the observation time."""
import base64
import datetime as dt
import json
import math
import os
import pathlib

import certifi
import cv2
import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv
from pymongo import MongoClient

from get_images import fetch
from threshold import find_spots, count_groups

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run(now=None):
    load_dotenv(ROOT / ".env")
    db = MongoClient(os.environ["MONGODB_URI"], tlsCAFile=certifi.where(),
                 serverSelectionTimeoutMS=20000)[os.environ["MONGODB_DB"]]
    cal = json.loads((ROOT / "models/calibration.json").read_text())
    rm = json.loads((ROOT / "models/risk_model.json").read_text())
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.date().isoformat()
    t_img = pd.Timestamp(f"{today}T{rm['image_hour_utc']:02d}:00:00Z")
    if pd.Timestamp(now) < t_img:
        raise RuntimeError("Wait until after the model's configured UTC observation time.")

    # Preserve the previous legacy image before anything can replace it.
    # Only copy it if its date corresponds to a successful daily result.
    old = db.latest.find_one({"_id": "latest"})
    if old and old.get("date") and old.get("jpg") and db.daily.find_one(
        {"date": old["date"], "status": "ok"}
    ):
        date = old["date"]
        db.images.update_one({"_id": date},
                             {"$setOnInsert": {"date": date, "jpg": old["jpg"]}},
                             upsert=True)

    previous_today = db.daily.find_one({"date": today, "status": "ok"})

    # 1. Today's image and OpenCV detection. Keep the existing detector and calibration.
    try:
        img = fetch(today)
        if img is None:
            raise RuntimeError("image download failed")
        r = find_spots(img)
        g = count_groups(r["mask"])
        row = {"date": today, "status": "ok", "model": cal["model"],
               "spots": r["count"], "groups": g,
               "area_frac": r["area_px"] / r["disk_area_px"],
               "est_sn": r["count"] + 10 * g,
               "sn_calibrated": cal["w_spots"] * r["count"] + cal["w_groups"] * g + cal["intercept"]}
        vis = cv2.imread(str(img))
        if vis is None:
            raise RuntimeError("downloaded image cannot be opened")
        for x, y, w, h in r["boxes"]:
            cv2.rectangle(vis, (x - 6, y - 6), (x + w + 6, y + h + 6), (0, 200, 255), 3)
        vis = cv2.resize(vis, (512, 512), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        jpg = base64.b64encode(buf.tobytes()).decode("ascii")
    except Exception as e:
        # A failed rerun must not destroy an already-valid observation.
        if previous_today is None:
            db.daily.replace_one({"date": today},
                                 {"date": today, "status": "failed", "error": "image processing failed"},
                                 upsert=True)
        print(f"Image processing failed ({type(e).__name__}); existing successful results retained.")
        raise RuntimeError("Daily image processing failed") from None

    # 2. SILSO preliminary estimates. A network failure does not invalidate the image.
    try:
        response = requests.get("https://sidc.be/SILSO/DATA/EISN/EISN_current.csv", timeout=60)
        response.raise_for_status()
        saved = 0
        for line in response.text.strip().split("\n"):
            p = [v.strip() for v in line.split(",") if v.strip()]
            if len(p) < 7:
                continue
            try:
                d = f"{int(p[0])}-{int(p[1]):02d}-{int(p[2]):02d}"
                record = {"date": d, "eisn": float(p[4]),
                          "eisn_std": float(p[5]), "stations": int(p[6])}
            except (ValueError, TypeError):
                continue
            db.eisn.update_one({"date": d}, {"$set": record}, upsert=True)
            saved += 1
        print("EISN days saved:", saved)
    except Exception as e:
        print("EISN not read:", type(e).__name__)

    # 3. Store flare history and count M/X flares in the original 24-hour window.
    mx_prev24, flares_ok = 0, False
    try:
        response = requests.get("https://services.swpc.noaa.gov/json/goes/primary/xray-flares-7-day.json",
                                timeout=60)
        response.raise_for_status()
        fl = response.json()
        if not isinstance(fl, list):
            raise ValueError("unexpected NOAA flare response")
        print("flares found:", len(fl))
        # Deduplicate by begin time, as the database already does.
        seen = {}
        for f in fl:
            if not isinstance(f, dict) or not f.get("begin_time"):
                raise ValueError("malformed flare record")
            seen[f["begin_time"]] = f
        for f in seen.values():
            db.flares.update_one({"begin_time": f["begin_time"]}, {"$set": f}, upsert=True)
            if str(f.get("max_class", ""))[:1] in ("M", "X"):
                t = pd.to_datetime(f["begin_time"], utc=True)
                if t_img - pd.Timedelta(hours=24) <= t < t_img:
                    mx_prev24 += 1
        flares_ok = True
    except Exception as e:
        print("Flares not read:", type(e).__name__)

    # 4. Preserve the exact two-day change and original fitted logistic model.
    risk_ok = False
    if flares_ok:
        try:
            prev = db.daily.find_one({"date": (now.date() - dt.timedelta(days=2)).isoformat(),
                                      "status": "ok"})
            area_change = row["area_frac"] - prev["area_frac"] if prev and "area_frac" in prev else 0.0
            x = {"area_frac": row["area_frac"], "groups": row["groups"], "spots": row["spots"],
                 "area_change": area_change, "mx_prev24": mx_prev24}
            z = rm["intercept"] + sum(c * (x[k] - mu) / sd
                                       for k, c, mu, sd in zip(rm["features"], rm["coef"], rm["mean"], rm["scale"]))
            if not math.isfinite(z):
                raise ValueError("invalid model score")
            # Algebraically equivalent to sigmoid(z), avoiding overflow.
            p_flare = float(1 / (1 + np.exp(-z))) if z >= 0 else float(np.exp(z) / (1 + np.exp(z)))
            level = "high" if p_flare >= rm["t_high"] else "medium" if p_flare >= rm["t_med"] else "low"
            row.update({"mx_prev24": mx_prev24, "area_change": area_change,
                        "risk_score": p_flare, "risk": level, "risk_model": rm["version"]})
            risk_ok = True
        except Exception as e:
            print("Activity model failed:", type(e).__name__)

    # Do not overwrite a complete prior observation with a degraded rerun.
    if not risk_ok and previous_today and previous_today.get("risk") in ("low", "medium", "high"):
        raise RuntimeError("Activity result unavailable; previous complete observation retained")

    # 5. Store a separate image for the date and the matching daily observation.
    # Replacing, rather than partial $set, removes stale fields from older failed attempts.
    db.images.replace_one({"_id": today}, {"_id": today, "date": today, "jpg": jpg}, upsert=True)
    db.daily.replace_one({"date": today}, row, upsert=True)
    # Keep legacy clients working, while the new API reads by date.
    db.latest.replace_one({"_id": "latest"}, {"_id": "latest", "date": today, "jpg": jpg}, upsert=True)
    print(row)
    if not risk_ok:
        # Image/count are valid; do not invent a LOW result when the flare feed is absent.
        raise RuntimeError("Image saved; activity level unavailable")


if __name__ == "__main__":
    run()
