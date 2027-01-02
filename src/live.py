"""Update the latest available intraday HMI detection. No change to daily or risk data."""
import base64
import datetime as dt
import os
import pathlib
import tempfile

import certifi
import cv2
import numpy as np
from dotenv import load_dotenv
from pymongo import MongoClient

from get_images import closest_image, screenshot, utc_stamp
from threshold import find_spots, count_groups

ROOT = pathlib.Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc
RECORD_ID = "latest"


def parse_utc(value):
    return dt.datetime.fromisoformat(utc_stamp(value).replace("Z", "+00:00"))


def process_image(png):
    """Run the original detector on a clean, full-disk 1024px screenshot."""
    vis = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if vis is None or vis.shape[:2] != (1024, 1024):
        raise ValueError("Unexpected HMI image dimensions")
    grey = cv2.cvtColor(vis, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(grey, 10, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError("Solar disk missing")
    largest = max(contours, key=cv2.contourArea)
    (cx, cy), radius = cv2.minEnclosingCircle(largest)
    # Reject obviously clipped, blank or malformed images rather than publishing false counts.
    if not (300 <= radius <= 460 and abs(cx - 512) <= 100 and abs(cy - 512) <= 100
            and cv2.contourArea(largest) >= 0.8 * np.pi * radius ** 2):
        raise ValueError("Unexpected solar disk geometry")
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "hmi.png"
        path.write_bytes(png)
        result = find_spots(path)
        groups = count_groups(result["mask"])
    area = result["area_px"] / result["disk_area_px"]
    if not 0 <= area <= 1:
        raise ValueError("Invalid spot area")
    for x, y, w, h in result["boxes"]:
        cv2.rectangle(vis, (x - 6, y - 6), (x + w + 6, y + h + 6), (0, 200, 255), 3)
    vis = cv2.resize(vis, (512, 512), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return {
        "spots": int(result["count"]),
        "groups": int(groups),
        "area_frac": float(area),
        "jpg": base64.b64encode(buf.tobytes()).decode("ascii"),
    }


def collect(collection, now=None):
    """One bounded collection cycle. Unchanged/older source frames are not reprocessed."""
    now = now or dt.datetime.now(UTC)
    attempt = utc_stamp(now)
    collection.update_one({"_id": RECORD_ID}, {"$setOnInsert": {"_id": RECORD_ID}}, upsert=True)

    def mark(status):
        # A slow earlier run must not change the status of a later check.
        collection.update_one(
            {"_id": RECORD_ID, "$or": [
                {"last_check_at": {"$exists": False}},
                {"last_check_at": {"$lte": attempt}},
            ]},
            {"$set": {"last_check_at": attempt, "last_check_status": status}},
        )

    try:
        source = closest_image(now)
        observed = source["date"]
        if parse_utc(observed) > parse_utc(now):
            raise ValueError("Source timestamp is in the future")
        old = collection.find_one({"_id": RECORD_ID}) or {}
        if old.get("observed_at") and old.get("jpg"):
            if observed < old["observed_at"]:
                mark("older_source")
                print("Upstream offered an older frame; retained the previous observation.")
                return
            if observed == old["observed_at"] and source["id"] == old.get("source_image_id"):
                mark("ok")
                print("Same HMI frame; checked without downloading again:", observed)
                return

        # Query the actual selected source timestamp, not the current clock.
        png = screenshot(observed)
        confirmation = closest_image(observed)
        if confirmation != source:
            raise RuntimeError("HMI source changed during image download")
        result = process_image(png)
        result.update({
            "observed_at": observed,
            "source_image_id": source["id"],
            "source": "NASA SDO/HMI continuum via Helioviewer",
            "processed_at": utc_stamp(dt.datetime.now(UTC)),
        })
        # The entire image and its associated metrics are updated together.
        # The query prevents an older concurrent collection from overwriting a newer frame.
        collection.update_one(
            {"_id": RECORD_ID, "$or": [
                {"observed_at": {"$exists": False}},
                {"observed_at": {"$lte": observed}},
            ]},
            {"$set": result},
        )
        mark("ok")
        print("HMI source time:", observed, "| spots:", result["spots"], "| groups:", result["groups"])
    except Exception as error:
        mark("failed")
        # Never print a MongoDB connection string or credentials.
        print("Live collection failed:", type(error).__name__, "| previous image retained.")
        raise RuntimeError("Live collection failed") from None


def run():
    load_dotenv(ROOT / ".env")
    with MongoClient(os.environ["MONGODB_URI"], tlsCAFile=certifi.where(),
                     serverSelectionTimeoutMS=20000) as client:
        db = client[os.environ["MONGODB_DB"]]
        collect(db.live_latest)


if __name__ == "__main__":
    run()
