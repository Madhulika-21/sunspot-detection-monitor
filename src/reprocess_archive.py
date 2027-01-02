"""Create separate historical HMI observations for daily records missing pictures.

These are NOT replacements for the original observations. Each picture, detected
spot count, group count, area and exact selected source timestamp travel together
in archive_reprocessed. Existing daily data remains untouched.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path

import certifi
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from get_images import closest_image, screenshot, utc_stamp
from live import process_image
from recover_archive_images import missing, parse_utc

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc


def new_observation(date, hour):
    day = dt.date.fromisoformat(date)
    nominal = dt.datetime.combine(day, dt.time(hour=hour), tzinfo=UTC)
    source = closest_image(nominal)
    observed = parse_utc(source["date"])
    if observed.date() != day or abs(observed - nominal) > dt.timedelta(minutes=30):
        raise ValueError("No HMI source within the required observation window")
    if observed > dt.datetime.now(UTC):
        raise ValueError("Source time is in the future")
    png = screenshot(source["date"])
    if closest_image(source["date"]) != source:
        raise ValueError("HMI source changed during download")
    result = process_image(png)
    return {
        "date": date, "spots": int(result["spots"]), "groups": int(result["groups"]),
        "area_frac": float(result["area_frac"]), "jpg": result["jpg"],
        "source_observed_at": source["date"], "source_image_id": str(source["id"]),
        "nominal_observed_at": utc_stamp(nominal), "processed_at": utc_stamp(dt.datetime.now(UTC)),
        "method": "opencv_reprocessed",
    }


def run(db, hour, apply=False, date=None):
    query = {"status": "ok"}
    if date:
        query["date"] = dt.date.fromisoformat(date).isoformat()
    rows = list(db.daily.find(query).sort("date", 1))
    targets, existing = [], []
    for row in rows:
        day = row["date"]
        if not missing(db, day):
            continue
        alt = db.archive_reprocessed.find_one({"_id": day, "date": day}, {"jpg": 1})
        if alt and alt.get("jpg"):
            existing.append(day)
        else:
            targets.append(day)
    print("Original-image gaps:", len(targets) + len(existing), "| Separate views already present:", len(existing))
    print("Mode:", "SAVE separate archive records" if apply else "PREVIEW only")
    saved, skipped = [], []
    for index, day in enumerate(targets, 1):
        print(f"[{index}/{len(targets)}] {day}", flush=True)
        try:
            result = new_observation(day, hour)
            if apply:
                # Do not save if the original picture appeared in the meantime.
                if not missing(db, day):
                    print("  Original image now available; skipped.")
                    continue
                changed = db.archive_reprocessed.update_one(
                    {"_id": day, "$or": [{"jpg": {"$exists": False}}, {"jpg": None}, {"jpg": ""}]},
                    {"$set": result}, upsert=True)
                if not (changed.modified_count == 1 or changed.upserted_id is not None):
                    print("  Existing separate observation retained.")
                    continue
            saved.append(day)
            print("  SAVED SEPARATELY" if apply else "  VERIFIED", "| Spots:", result["spots"],
                  "| Groups:", result["groups"], "| Source:", result["source_observed_at"], flush=True)
        except Exception as e:
            skipped.append(day)
            print("  NOT SAVED:", str(e) if type(e) is ValueError else type(e).__name__, flush=True)
    print("\n========== REPROCESSED ARCHIVE SUMMARY ==========")
    print("Separate images saved" if apply else "Separate candidates verified", len(saved))
    print("Already available:", len(existing))
    print("Remaining:", len(skipped))
    print("Skipped dates:", ", ".join(skipped) if skipped else "None")
    print("Original daily data, risk, validation, live and latest records unchanged.")
    return saved, skipped


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--expect-db", required=True)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--date", help="Optional YYYY-MM-DD")
    args = p.parse_args()
    load_dotenv(ROOT / ".env")
    db_name = os.environ["MONGODB_DB"]
    if db_name != args.expect_db:
        raise SystemExit("Database mismatch: nothing written.")
    hour = int(json.loads((ROOT / "models/risk_model.json").read_text())["image_hour_utc"])
    print("Database:", db_name)
    with MongoClient(os.environ["MONGODB_URI"], tlsCAFile=certifi.where(),
                     serverSelectionTimeoutMS=20000) as client:
        run(client[db_name], hour, args.apply, args.date)


if __name__ == "__main__":
    main()
