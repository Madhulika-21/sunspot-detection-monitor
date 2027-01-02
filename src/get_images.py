"""Download HMI continuum screenshots without mixing daily and intraday files."""

import datetime as dt
import pathlib
import time
import requests


API = "https://api.helioviewer.org/v1/takeScreenshot/"
CLOSEST_API = "https://api.helioviewer.org/v1/getClosestImage/"

OUT = pathlib.Path(__file__).resolve().parents[1] / "data/images"
OUT.mkdir(parents=True, exist_ok=True)


def utc_stamp(value):
    """Normalize a Helioviewer timestamp to UTC."""

    if isinstance(value, str):
        value = dt.datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)

    return value.astimezone(
        dt.timezone.utc
    ).isoformat(
        timespec="microseconds"
    ).replace("+00:00", "Z")


def closest_image(when):
    """Retrieve the closest available HMI source image metadata."""

    response = requests.get(
        CLOSEST_API,
        params={
            "date": utc_stamp(when)[:19] + "Z",
            "sourceId": 18
        },
        timeout=60,
    )

    if not response.ok:
        print("Helioviewer metadata HTTP status:", response.status_code)
        print("Response:", response.text[:300])

    response.raise_for_status()

    meta = response.json()

    # Never substitute the requested time for missing image metadata.
    if (
        not isinstance(meta, dict)
        or meta.get("id") is None
        or not meta.get("date")
    ):
        raise ValueError("Missing HMI source metadata")

    return {
        "id": str(meta["id"]),
        "date": utc_stamp(meta["date"])
    }


def screenshot(when):
    """Download the same image geometry used in the OpenCV research."""

    params = {
        "date": utc_stamp(when)[:19] + "Z",
        "imageScale": 2.4204409,
        "layers": "[SDO,HMI,HMI,continuum,1,100]",
        "events": "",
        "eventLabels": "false",
        "x0": 0,
        "y0": 0,
        "width": 1024,
        "height": 1024,
        "display": "true",
        "watermark": "false",
    }

    for attempt in range(3):
        try:
            r = requests.get(
                API,
                params=params,
                timeout=120
            )

            if (
                r.status_code == 200
                and r.headers.get("content-type", "").startswith("image")
                and r.content.startswith(b"\x89PNG\r\n\x1a\n")
            ):
                return r.content

            print(
                "Screenshot unavailable; HTTP status:",
                r.status_code
            )

        except requests.RequestException as e:
            print(
                "Screenshot request failed:",
                type(e).__name__
            )

        if attempt < 2:
            time.sleep(5 * (attempt + 1))

    raise RuntimeError("HMI screenshot download failed")


def fetch(day, when=None):
    """Download daily or intraday imagery using separate cache paths."""

    day = dt.date.fromisoformat(day).isoformat()

    # Preserve original daily research images.
    if when is None:
        when = f"{day}T12:00:00Z"
        path = OUT / f"{day}.png"

        if path.exists():
            return path

    else:
        # Intraday images must not overwrite daily research images.
        stamp = utc_stamp(when)

        filename = (
            stamp.replace(":", "").replace(".", "-")
            + ".png"
        )

        path = OUT / "intraday" / filename

        if path.exists():
            return path

    try:
        content = screenshot(when)

        path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        temp = path.with_suffix(".png.part")

        temp.write_bytes(content)
        temp.replace(path)

        return path

    except (RuntimeError, ValueError, OSError) as e:
        print("Image unavailable:", type(e).__name__)
        return None


def fetch_now():
    """Download imagery for the current UTC request time."""

    now = dt.datetime.now(dt.timezone.utc)

    return fetch(
        now.date().isoformat(),
        when=now
    )


if __name__ == "__main__":

    day = dt.date(2024, 1, 1)

    end = dt.date.today() - dt.timedelta(days=1)

    while day <= end:

        fetch(day.isoformat())

        print("done", day)

        time.sleep(1)

        day += dt.timedelta(days=2)