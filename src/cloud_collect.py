"""GitHub Actions entry point for the already-tested Sunspot collectors."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path

import certifi
from pymongo import MongoClient
import daily
import live

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc


def daily_targets(now, hour, explicit=None):
    if explicit:
        day = dt.date.fromisoformat(explicit)
        if day.isoformat() != explicit:
            raise ValueError("Use YYYY-MM-DD")
        if dt.datetime.combine(day, dt.time(hour=hour), tzinfo=UTC) > now:
            raise ValueError("The nominal daily observation time has not arrived")
        return [day]
    today = now.date()
    targets = [today - dt.timedelta(days=1)]
    if now >= dt.datetime.combine(today, dt.time(hour=hour), tzinfo=UTC):
        targets.append(today)
    return targets


def stored_state(db, day):
    date = day.isoformat()
    row = db.daily.find_one({"date": date, "status": "ok"})
    image = db.images.find_one({"_id": date, "date": date}, {"jpg": 1})
    complete = bool(row and row.get("risk") in ("low", "medium", "high")
                    and image and image.get("jpg"))
    return row, complete


def collect_daily(db, db_name, now, hour, explicit=None):
    failures = []
    for day in daily_targets(now, hour, explicit):
        date = day.isoformat()
        print("Checking daily observation:", date, flush=True)
        try:
            previous, complete = stored_state(db, day)
            if complete:
                print("Already complete; no changes:", date, flush=True)
                continue
            if previous and not previous.get("source_image_id"):
                # An old successful daily record may not record the original source.
                # Do not replace those historical measurements during automatic catch-up.
                print("Existing legacy research retained; manual archive recovery only:", date, flush=True)
                failures.append(date)
                continue
            daily.run(now=now, target_date=date, expect_db=db_name)
            _, complete = stored_state(db, day)
            if not complete:
                raise RuntimeError("Daily result or matching image is incomplete")
            print("Daily image and activity result verified:", date, flush=True)
        except Exception as exc:
            failures.append(date)
            print("Daily attempt incomplete:", date, type(exc).__name__, flush=True)
    if failures:
        raise RuntimeError("Daily collection incomplete for " + ", ".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["live", "daily"])
    parser.add_argument("--date", default="", help="Optional explicit UTC daily date")
    args = parser.parse_args()
    db_name = os.environ.get("MONGODB_DB", "").strip()
    uri = os.environ.get("MONGODB_URI", "")
    if not db_name or not uri:
        raise SystemExit("Set the repository variable MONGODB_DB and secret MONGODB_URI")
    print("Target database:", db_name, flush=True)
    with MongoClient(uri, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=20000) as client:
        db = client[db_name]
        # Verify authentication and access before calling the collectors.
        db.command("ping")
        if args.mode == "live":
            live.collect(db.live_latest)
            doc = db.live_latest.find_one({"_id": "latest"}, {"jpg": 1, "observed_at": 1, "last_check_status": 1, "last_check_at": 1, "spots": 1})
            if not doc or not doc.get("jpg") or not doc.get("observed_at"):
                raise RuntimeError("No live image saved")
            if doc.get("last_check_status") != "ok":
                raise RuntimeError("Latest source check was not successful; saved image retained")
            print("Cloud live observation verified:", doc["observed_at"], "| Spots:", doc.get("spots"), flush=True)
            print("Last source check:", doc.get("last_check_at"), flush=True)
        else:
            model = json.loads((ROOT / "models/risk_model.json").read_text())
            collect_daily(db, db_name, dt.datetime.now(UTC), int(model["image_hour_utc"]), args.date or None)


if __name__ == "__main__":
    main()
