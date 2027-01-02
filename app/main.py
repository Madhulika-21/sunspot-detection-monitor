"""Read-only Flask API for the Sunspot Monitor dashboard."""
import base64
import binascii
import datetime as dt
import math
import os
import time

import certifi
import numpy as np
import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request
from flask_cors import CORS
from pymongo import MongoClient
from pymongo.errors import PyMongoError

load_dotenv()
app = Flask(__name__)
# A comma-separated allowlist. The hosted frontend URL belongs here, not its path.
origins = [origin.strip() for origin in os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",") if origin.strip()]
CORS(app, resources={r"/api/*": {"origins": origins}})
db = MongoClient(os.environ["MONGODB_URI"], tlsCAFile=certifi.where(),
                 serverSelectionTimeoutMS=20000)[os.environ["MONGODB_DB"]]


def clean(d):
    return {k: v for k, v in d.items() if k != "_id"}


@app.errorhandler(PyMongoError)
def database_unavailable(_error):
    # Never return connection-string or database internals to the browser.
    return jsonify({"error": "database temporarily unavailable"}), 503


@app.get("/")
def home():
    return "Sunspot API is running. Try /api/live, /api/today, /api/history, /api/validation, /api/flares, /api/image or /api/xray?range=1d"


@app.get("/api/live")
def live():
    """Read one atomic snapshot. Live data never falls back to a daily image."""
    d = db.live_latest.find_one({"_id": "latest"}) or {}
    observation = None
    if d.get("observed_at") and d.get("jpg"):
        fields = ("observed_at", "processed_at", "source_image_id", "source",
                  "spots", "groups", "area_frac", "jpg")
        observation = {key: d.get(key) for key in fields}
    response = jsonify({
        "observation": observation,
        "last_check_at": d.get("last_check_at"),
        "last_check_status": d.get("last_check_status"),
        "server_time": dt.datetime.now(dt.timezone.utc).isoformat(),
    })
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/today")
def today():
    d = db.daily.find_one({"status": "ok"}, sort=[("date", -1)])
    if not d:
        return jsonify({"error": "no data yet"}), 404
    d = clean(d)
    e = db.eisn.find_one({"date": d["date"]})
    if e:
        d["eisn"] = e["eisn"]
        d["eisn_stations"] = e.get("stations")
    return jsonify(d)


@app.get("/api/history")
def history():
    try:
        days = int(request.args.get("days", 60))
    except (TypeError, ValueError):
        return jsonify({"error": "days must be an integer from 1 to 366"}), 400
    if not 1 <= days <= 366:
        return jsonify({"error": "days must be between 1 and 366"}), 400
    rows = [clean(r) for r in db.daily.find({"status": "ok"},
                    sort=[("date", -1)], limit=days)][::-1]
    eisn = {e["date"]: e for e in db.eisn.find({"date": {"$in": [r["date"] for r in rows]}})}
    for r in rows:
        if r["date"] in eisn:
            r["eisn"] = eisn[r["date"]]["eisn"]
    return jsonify(rows)


@app.get("/api/archive")
def archive():
    """Return daily metadata and whether a matching processed picture exists."""
    rows = [clean(r) for r in db.daily.find({"status": "ok"},
                        sort=[("date", -1)], limit=366)]
    dates = [r["date"] for r in rows]
    image_records = {r["date"]: r for r in db.images.find(
        {"date": {"$in": dates}, "jpg": {"$exists": True, "$nin": ["", None]}},
        {"date": 1, "recovery": 1}) if r.get("_id") == r.get("date")}
    image_dates = set(image_records)
    legacy = db.latest.find_one({"_id": "latest", "date": {"$in": dates},
                                 "jpg": {"$exists": True, "$nin": ["", None]}}, {"date": 1})
    if legacy and legacy.get("date"):
        image_dates.add(legacy["date"])
    alternates = {r["date"]: clean(r) for r in db.archive_reprocessed.find(
        {"date": {"$in": dates}, "jpg": {"$exists": True, "$nin": ["", None]}},
        {"date": 1, "spots": 1, "groups": 1, "area_frac": 1,
         "source_observed_at": 1, "source_image_id": 1, "processed_at": 1, "method": 1})
        if r.get("_id") == r.get("date")}
    eisn = {r["date"]: r.get("eisn") for r in db.eisn.find({"date": {"$in": dates}})}
    for row in rows:
        row["has_image"] = row["date"] in image_dates
        if not row["has_image"] and row["date"] in alternates:
            row["reprocessed_observation"] = alternates[row["date"]]
        recovery = image_records.get(row["date"], {}).get("recovery")
        if recovery:
            row["image_recovery"] = recovery
        if row["date"] in eisn:
            row["eisn"] = eisn[row["date"]]
    return jsonify(rows)


@app.get("/api/validation")
def validation():
    rows = [clean(r) for r in db.validation.find(sort=[("date", 1)])]
    test = [r for r in rows if r["date"] >= "2026-01-01"]
    stats = {}
    if len(test) > 2:
        pred = np.array([r["sn_calibrated"] for r in test], dtype=float)
        true = np.array([r["sn"] for r in test], dtype=float)
        if np.isfinite(pred).all() and np.isfinite(true).all():
            corr = float(np.corrcoef(pred, true)[0, 1]) if np.std(pred) and np.std(true) else None
            stats = {"test_days": len(test),
                     "correlation": corr if corr is not None and math.isfinite(corr) else None,
                     "mean_abs_error": float(np.abs(pred - true).mean())}
    return jsonify({"rows": rows, "stats": stats})


@app.get("/api/flares")
def flares():
    return jsonify([clean(f) for f in
                    db.flares.find(sort=[("begin_time", -1)], limit=40)])


_flare_cache = {"checked": 0, "data": None}


@app.get("/api/flares/recent")
def recent_flares():
    """Independent NOAA feed. Read-only; database history is a fallback."""
    if _flare_cache["data"] is not None and time.time() - _flare_cache["checked"] < 300:
        return jsonify(_flare_cache["data"])
    checked_at = dt.datetime.now(dt.timezone.utc).isoformat()
    try:
        result = requests.get("https://services.swpc.noaa.gov/json/goes/primary/xray-flares-7-day.json",
                              timeout=15)
        result.raise_for_status()
        raw = result.json()
        if not isinstance(raw, list):
            raise ValueError("invalid NOAA response")
        records = {}
        for f in raw:
            if not isinstance(f, dict) or not f.get("begin_time"):
                raise ValueError("invalid flare event")
            records[f["begin_time"]] = {"begin_time": f["begin_time"], "max_class": f.get("max_class")}
        rows = [records[key] for key in sorted(records, reverse=True)[:40]]
        data = {"rows": rows, "status": "ok", "checked_at": checked_at}
    except (requests.RequestException, ValueError, TypeError, KeyError):
        previous = _flare_cache["data"]
        rows = previous["rows"] if previous else [
            {"begin_time": f.get("begin_time"), "max_class": f.get("max_class")}
            for f in db.flares.find(sort=[("begin_time", -1)], limit=40)]
        data = {"rows": rows, "status": "fallback", "checked_at": checked_at}
    _flare_cache.update({"checked": time.time(), "data": data})
    return jsonify(data)


@app.get("/api/image")
def image():
    """Only return a picture belonging to the requested successful observation."""
    date = request.args.get("d")
    if date is not None:
        try:
            if dt.date.fromisoformat(date).isoformat() != date:
                raise ValueError
        except ValueError:
            return jsonify({"error": "d must be a date in YYYY-MM-DD format"}), 400
        observation = db.daily.find_one({"date": date, "status": "ok"})
    else:
        observation = db.daily.find_one({"status": "ok"}, sort=[("date", -1)])
    if not observation:
        return jsonify({"error": "observation unavailable"}), 404
    date = observation["date"]

    # Each new daily observation has its own image, keyed by date.
    d = db.images.find_one({"_id": date, "date": date})
    # Backwards compatibility: the old collection held a single image.
    # Never substitute it for an earlier date.
    if not d:
        d = db.latest.find_one({"_id": "latest", "date": date})
    if not d or not d.get("jpg"):
        return jsonify({"error": "image unavailable for the requested date"}), 404
    try:
        jpg = base64.b64decode(d["jpg"], validate=True)
        if not jpg:
            raise ValueError
    except (ValueError, TypeError, binascii.Error):
        return jsonify({"error": "stored image is unavailable"}), 404
    response = Response(jpg, mimetype="image/jpeg")
    # A manual rerun may update today's image and corresponding detection.
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/archive/reprocessed-image")
def reprocessed_image():
    """Only return the alternate image, never masquerade as original daily data."""
    date = request.args.get("d", "")
    try:
        if dt.date.fromisoformat(date).isoformat() != date:
            raise ValueError
    except ValueError:
        return jsonify({"error": "d must be a date in YYYY-MM-DD format"}), 400
    d = db.archive_reprocessed.find_one({"_id": date, "date": date})
    if not d or not d.get("jpg"):
        return jsonify({"error": "reprocessed image unavailable"}), 404
    try:
        jpg = base64.b64decode(d["jpg"], validate=True)
        if not jpg:
            raise ValueError
    except (ValueError, TypeError, binascii.Error):
        return jsonify({"error": "stored reprocessed image is unavailable"}), 404
    response = Response(jpg, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "no-store"
    return response


XRAY_FILES = {"today": "xrays-1-day.json", "1d": "xrays-1-day.json",
              "3d": "xrays-3-day.json", "7d": "xrays-7-day.json"}
_xray_cache = {}


@app.get("/api/xray")
def xray():
    rng = request.args.get("range", "1d")
    name = XRAY_FILES.get(rng)
    if not name:
        return jsonify({"error": "range must be today, 1d, 3d or 7d"}), 400
    hit = _xray_cache.get(name)
    if hit and time.time() - hit[0] < 300:
        rows = hit[1]
    else:
        try:
            result = requests.get("https://services.swpc.noaa.gov/json/goes/primary/" +
                                  name, timeout=15)
            result.raise_for_status()
            raw = result.json()
            if not isinstance(raw, list):
                raise ValueError("unexpected X-ray response")
            seen = {}
            for r in raw:
                if "energy" in r and not str(r["energy"]).startswith("0.1"):
                    continue
                f = r.get("flux")
                if isinstance(f, (float, int)) and math.isfinite(f) and f > 0 and r.get("time_tag"):
                    t = dt.datetime.fromisoformat(str(r["time_tag"]).replace("Z", "+00:00"))
                    if t.tzinfo is None:
                        t = t.replace(tzinfo=dt.timezone.utc)
                    seen[t.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")] = f
            rows = [{"t": t, "flux": seen[t]} for t in sorted(seen)]
            _xray_cache[name] = (time.time(), rows)
        except (requests.RequestException, ValueError, TypeError, KeyError):
            return jsonify({"error": "NOAA X-ray data temporarily unavailable"}), 502
    if rng == "today":
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
        start = dt.datetime.now(ist).replace(hour=0, minute=0, second=0, microsecond=0)
        rows = [r for r in rows if dt.datetime.fromisoformat(
            r["t"].replace("Z", "+00:00")) >= start]
    step = max(1, math.ceil(len(rows) / 700))
    sampled = rows[::step]
    if rows and sampled[-1] != rows[-1]:
        sampled.append(rows[-1])
    return jsonify(sampled)


if __name__ == "__main__":
    app.run(debug=False, port=5000)
