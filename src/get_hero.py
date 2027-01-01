import datetime as dt, math, pathlib
import cv2, numpy as np, requests

API = "https://api.helioviewer.org/v1/takeScreenshot/"
OUT = pathlib.Path("web/public/sun")
OUT.mkdir(parents=True, exist_ok=True)
SCALE = 1.8        # arcseconds per pixel
SIZE = 1200

def sun_radius_arcsec(day):
    doy = day.timetuple().tm_yday
    dist = 1 - 0.01672 * math.cos(2 * math.pi * (doy - 3) / 365.25)
    return 959.63 / dist

def grab(wavelength, when):
    params = {
        "date": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "imageScale": SCALE,
        "layers": f"[SDO,AIA,AIA,{wavelength},1,100]",
        "events": "", "eventLabels": "false",
        "x0": 0, "y0": 0, "width": SIZE, "height": SIZE,
        "display": "true", "watermark": "false",
    }
    r = requests.get(API, params=params, timeout=180)
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image"):
        raise RuntimeError(f"server said {r.status_code}: {r.text[:200]}")
    return cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)

def make_transparent(img, radius_px):
    h, w = img.shape[:2]
    lum = img.max(axis=2).astype(np.float32) / 255.0
    yy, xx = np.mgrid[0:h, 0:w]
    rr = np.hypot(xx - (w - 1) / 2, yy - (h - 1) / 2)
    disk = np.clip((radius_px - rr) / 3.0 + 0.5, 0, 1)      # solid inside the Sun, soft edge
    glow = np.clip((lum - 0.04) * 2.4, 0, 1)                 # corona and prominences outside the edge
    alpha = np.maximum(disk, glow)
    rgb = np.clip(img.astype(np.float32) / np.maximum(alpha, 1e-3)[..., None], 0, 255)
    out = np.dstack([rgb.astype(np.uint8), (alpha * 255).astype(np.uint8)])
    return cv2.resize(out, (1000, 1000), interpolation=cv2.INTER_AREA)

when = dt.datetime.utcnow() - dt.timedelta(minutes=20)
radius_px = sun_radius_arcsec(when.date()) / SCALE * 0.995

for name, wavelength in [("light", 171), ("dark", 304)]:
    print("downloading", name, wavelength, "...")
    img = grab(wavelength, when)
    path = OUT / f"hero-{name}.webp"
    ok = cv2.imwrite(str(path), make_transparent(img, radius_px), [cv2.IMWRITE_WEBP_QUALITY, 90])
    if not ok:
        raise RuntimeError("could not write the WebP file")
    print("saved", path, round(path.stat().st_size / 1024), "KB")