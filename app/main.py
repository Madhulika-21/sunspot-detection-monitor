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
    return "Sunspot API is running. Try /api/today, /api/history, /api/validation, /api/flares, /api/image or /api/xray?range=1d"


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
                                  name, timeout=60)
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
                    seen[r["time_tag"]] = f
            rows = [{"t": t, "flux": seen[t]} for t in sorted(seen)]
            _xray_cache[name] = (time.time(), rows)
        except (requests.RequestException, ValueError, TypeError, KeyError):
            return jsonify({"error": "NOAA X-ray data temporarily unavailable"}), 502
    if rng == "today":
        start = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime())
        rows = [r for r in rows if r["t"] >= start]
    step = max(1, len(rows) // 700)
    return jsonify(rows[::step])


if __name__ == "__main__":
    app.run(debug=False, port=5000)
