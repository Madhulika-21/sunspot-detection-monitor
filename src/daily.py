"""Standardized daily OpenCV job with date-specific recovery and verified source time."""
import argparse
import datetime as dt
import json
import math
import os
import pathlib

import certifi
import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv
from pymongo import MongoClient

from get_images import closest_image, screenshot, utc_stamp
from live import process_image

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run(now=None, target_date=None, expect_db=None):
    load_dotenv(ROOT / ".env")
    db_name = os.environ["MONGODB_DB"]
    if expect_db is not None and db_name != expect_db:
        raise RuntimeError("Database name does not match --expect-db. Nothing was written.")
    db = MongoClient(os.environ["MONGODB_URI"], tlsCAFile=certifi.where(),
                     serverSelectionTimeoutMS=20000)[db_name]
    cal = json.loads((ROOT / "models/calibration.json").read_text())
    rm = json.loads((ROOT / "models/risk_model.json").read_text())
    now = now or dt.datetime.now(dt.timezone.utc)
    now = pd.Timestamp(now)
    if now.tzinfo is None:
        raise ValueError("Use a timezone-aware current time")
    now = now.tz_convert("UTC")
    target = dt.date.fromisoformat(target_date) if target_date else now.date()
    today = target.isoformat()
    t_img = pd.Timestamp(f"{today}T{rm['image_hour_utc']:02d}:00:00Z")
    if now < t_img:
        raise RuntimeError("Wait until after the model's configured UTC observation time.")
    print("Database:", db_name, "| Target daily observation:", t_img.isoformat())
    previous_today = db.daily.find_one({"date": today, "status": "ok"})
    existing_image = db.images.find_one({"_id": today, "date": today}, {"jpg": 1})
    if previous_today and previous_today.get("risk") in ("low", "medium", "high") and existing_image and existing_image.get("jpg"):
        print("Daily observation and matching date image already stored. No change:", today)
        return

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

    # 1. Verify the actual HMI source selected for the nominal observation time.
    # A conservative 30-minute tolerance avoids silently using a different period.
    try:
        source = closest_image(t_img.to_pydatetime())
        actual = pd.Timestamp(source["date"])
        if actual > now or actual.date() != target or abs(actual - t_img) > pd.Timedelta(minutes=30):
            print("Nearest source:", source["date"], "| Expected:", t_img.isoformat())
            raise ValueError("No suitable HMI image within 30 minutes of the daily target")
        png = screenshot(source["date"])
        if closest_image(source["date"]) != source:
            raise RuntimeError("HMI source selection changed during download")
        r = process_image(png)
        jpg = r["jpg"]
        row = {
            "date": today, "status": "ok", "model": cal["model"],
            "spots": r["spots"], "groups": r["groups"], "area_frac": r["area_frac"],
            "est_sn": r["spots"] + 10 * r["groups"],
            "sn_calibrated": cal["w_spots"] * r["spots"] + cal["w_groups"] * r["groups"] + cal["intercept"],
            "nominal_observed_at": utc_stamp(t_img.to_pydatetime()),
            "source_observed_at": source["date"],
            "source_image_id": source["id"],
            "processed_at": utc_stamp(dt.datetime.now(dt.timezone.utc)),
        }
        print("Selected HMI source time:", source["date"])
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
        # The rolling seven-day feed cannot establish a complete earlier 24-hour window.
        flares_ok = (t_img - pd.Timedelta(hours=24) >= now - pd.Timedelta(days=7))
        if not flares_ok:
            print("Target is outside the rolling seven-day flare feed; activity level unavailable.")
    except Exception as e:
        print("Flares not read:", type(e).__name__)

    # 4. Preserve the exact two-day change and original fitted logistic model.
    risk_ok = False
    if flares_ok:
        try:
            prev = db.daily.find_one({"date": (target - dt.timedelta(days=2)).isoformat(),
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
    image_record = {
        "_id": today, "date": today, "jpg": jpg,
        "source_observed_at": row["source_observed_at"],
        "source_image_id": row["source_image_id"],
    }
    db.images.replace_one({"_id": today}, image_record, upsert=True)
    db.daily.replace_one({"date": today}, row, upsert=True)
    # Backfilling an earlier date must never change the latest pointer to an older image.
    db.latest.update_one({"_id": "latest"}, {"$setOnInsert": {"_id": "latest"}}, upsert=True)
    db.latest.replace_one(
        {"_id": "latest", "$or": [{"date": {"$exists": False}}, {"date": {"$lte": today}}]},
        {**image_record, "_id": "latest"},
    )
    print(row)
    if not risk_ok:
        # Image/count are valid; do not invent a LOW result when the flare feed is absent.
        raise RuntimeError("Image saved; activity level unavailable")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Collect or recover a fixed-time daily observation.")
    parser.add_argument("--date", help="UTC observation date in YYYY-MM-DD (default: current UTC date)")
    parser.add_argument("--expect-db", help="Refuse to run unless MONGODB_DB matches this value")
    args = parser.parse_args()
    run(target_date=args.date, expect_db=args.expect_db)
