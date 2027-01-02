"""Backfill missing annotated daily pictures without rewriting research records.

Uses an existing local raw image first (legacy records without exact source ID),
then tries the closest HMI frame to the recorded/nominal UTC observation.
Only saves if spots, groups AND spot-area fraction match the stored result.
Run from the project root with --expect-db sunspot_test --apply.
"""
import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path

import certifi
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from get_images import closest_image, screenshot, utc_stamp
from live import process_image

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc


def parse_utc(value):
    return dt.datetime.fromisoformat(utc_stamp(value).replace("Z", "+00:00"))


def metrics_match(row, result):
    # Require all recorded detector measurements, not just the box count.
    try:
        return (row["spots"] == result["spots"]
                and row["groups"] == result["groups"]
                and math.isclose(float(row["area_frac"]), float(result["area_frac"]),
                                 rel_tol=1e-8, abs_tol=1e-12))
    except (KeyError, TypeError, ValueError):
        return False


def missing(db, date):
    doc = db.images.find_one({"_id": date})
    if doc and doc.get("jpg"):
        return False
    legacy = db.latest.find_one({"_id": "latest", "date": date})
    return not (legacy and legacy.get("jpg"))


def build_candidate(row, hour):
    day = dt.date.fromisoformat(row["date"])
    nominal = dt.datetime.combine(day, dt.time(hour=hour), tzinfo=UTC)
    target = parse_utc(row.get("source_observed_at") or row.get("nominal_observed_at") or nominal)
    expected_id = row.get("source_image_id")
    local = ROOT / "data" / "images" / (row["date"] + ".png")
    if local.is_file() and not expected_id and not row.get("source_observed_at"):
        try:
            result = process_image(local.read_bytes())
            if metrics_match(row, result):
                return result, {"method": "local_raw", "recovered_at": utc_stamp(dt.datetime.now(UTC)),
                                "source_identity_verified": False}
            print("  Local image measurements differ; trying HMI source.")
        except Exception as e:
            print("  Local image rejected:", type(e).__name__)
    source = closest_image(target)
    observed = parse_utc(source["date"])
    if observed.date() != day or abs(observed - nominal) > dt.timedelta(minutes=30):
        raise ValueError("HMI source is outside the daily observation window")
    if expected_id is not None and str(expected_id) != str(source["id"]):
        raise ValueError("Source image ID differs from the recorded measurement")
    if row.get("source_observed_at") and observed != parse_utc(row["source_observed_at"]):
        raise ValueError("Source time differs from the recorded measurement")
    png = screenshot(source["date"])
    if closest_image(source["date"]) != source:
        raise ValueError("HMI source changed during download")
    result = process_image(png)
    if not metrics_match(row, result):
        print("  Stored:", row.get("spots"), row.get("groups"), row.get("area_frac"))
        print("  Candidate:", result.get("spots"), result.get("groups"), result.get("area_frac"))
        raise ValueError("Detector measurements differ; original data retained")
    return result, {"method": "helioviewer_reprocessed",
                    "source_observed_at": source["date"], "source_image_id": str(source["id"]),
                    "source_identity_verified": bool(expected_id is not None and row.get("source_observed_at")),
                    "recovered_at": utc_stamp(dt.datetime.now(UTC))}


def save_missing(db, row, result, provenance):
    date = row["date"]
    # Check again before writing. Never replace an existing valid image.
    current = db.daily.find_one({"_id": row["_id"], "status": "ok"})
    if not current or any(current.get(k) != row.get(k) for k in
                          ("date", "spots", "groups", "area_frac", "source_image_id", "source_observed_at")):
        return False
    if not missing(db, date):
        return False
    record = {"date": date, "jpg": result["jpg"], "recovery": provenance}
    if provenance.get("source_observed_at"):
        record["source_observed_at"] = provenance["source_observed_at"]
        record["source_image_id"] = provenance["source_image_id"]
    # Only fill a genuinely missing/empty date-keyed image. If another collector
    # inserts a valid image concurrently, the unique _id prevents overwrite.
    try:
        changed = db.images.update_one(
            {"_id": date, "$and": [
                {"$or": [{"date": date}, {"date": {"$exists": False}}]},
                {"$or": [{"jpg": {"$exists": False}}, {"jpg": None}, {"jpg": ""}]},
            ]},
            {"$set": record}, upsert=True)
        return changed.modified_count == 1 or changed.upserted_id is not None
    except DuplicateKeyError:
        return False


def run(db, hour, apply=False, date=None):
    query = {"status": "ok"}
    if date:
        query["date"] = dt.date.fromisoformat(date).isoformat()
    rows = list(db.daily.find(query).sort("date", 1))
    targets = [row for row in rows if missing(db, row["date"])]
    print("Successful daily records:", len(rows), "| Missing images:", len(targets))
    print("Mode:", "SAVE matched images only" if apply else "PREVIEW only (no database changes)")
    recovered, skipped = [], []
    for index, row in enumerate(targets, 1):
        day = row["date"]
        print(f"[{index}/{len(targets)}] {day}", flush=True)
        try:
            result, provenance = build_candidate(row, hour)
            if apply and not save_missing(db, row, result, provenance):
                skipped.append(day)
                print("  SKIPPED: existing data changed; no overwrite.")
                continue
            recovered.append(day)
            print("  SAVED" if apply else "  MATCHED", provenance["method"], "| Spots:", result["spots"], "| Groups:", result["groups"], flush=True)
        except Exception as e:
            skipped.append(day)
            # Avoid printing connection strings or other private information.
            print("  NOT RECOVERED:", str(e) if type(e) is ValueError else type(e).__name__, flush=True)
    print("\n========== ARCHIVE RECOVERY SUMMARY ==========")
    print("Images saved" if apply else "Candidates verified", len(recovered))
    print("Remaining/skipped:", len(skipped))
    print("Skipped dates:", ", ".join(skipped) if skipped else "None")
    print("Daily research, risk, validation and live/latest records were not modified.")
    return recovered, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-db", required=True, help="Exact expected target database name")
    parser.add_argument("--apply", action="store_true", help="Save verified missing images")
    parser.add_argument("--date", help="Optional single date to recover (YYYY-MM-DD)")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    db_name = os.environ["MONGODB_DB"]
    if args.expect_db != db_name:
        raise SystemExit("Database mismatch. Nothing written.")
    model = json.loads((ROOT / "models/risk_model.json").read_text())
    hour = int(model["image_hour_utc"])
    print("Database:", db_name)
    with MongoClient(os.environ["MONGODB_URI"], tlsCAFile=certifi.where(),
                     serverSelectionTimeoutMS=20000) as client:
        run(client[db_name], hour, args.apply, args.date)


if __name__ == "__main__":
    main()
