import json, pathlib
import cv2, numpy as np, pandas as pd
from threshold import find_spots

rm = json.loads(pathlib.Path("models/risk_model.json").read_text())
cal = json.loads(pathlib.Path("models/calibration.json").read_text())
m = pd.read_csv("data/compare.csv", parse_dates=["date"]).sort_values("date").reset_index(drop=True)
fl = pd.read_csv("data/flares_hek.csv", parse_dates=["start"])
mx = fl[fl["goes_class"].str[0].isin(["M", "X"])]["start"].sort_values().to_numpy()

def count_between(a, b):
    return int(np.searchsorted(mx, b.to_datetime64()) - np.searchsorted(mx, a.to_datetime64()))

H24 = pd.Timedelta(hours=24)
t0 = m["date"] + pd.Timedelta(hours=12)
m["mx_prev24"] = [count_between(t - H24, t) for t in t0]
m["next_flare"] = [count_between(t, t + H24) > 0 for t in t0]
gap = m["date"].diff().dt.days
m["area_change"] = np.where(gap == 2, m["area_frac"].diff(), 0.0)

def risk(row):
    z = rm["intercept"] + sum(c * (row[k] - mu) / sd
                              for k, c, mu, sd in zip(rm["features"], rm["coef"], rm["mean"], rm["scale"]))
    p = 1 / (1 + np.exp(-z))
    return pd.Series({"score": p, "level": "high" if p >= rm["t_high"] else "medium" if p >= rm["t_med"] else "low"})

m[["score", "level"]] = m.apply(risk, axis=1)

test = m[m["date"] >= "2026-01-01"]      # only days the model never saw
def pick(level, n):
    sub = test[test["level"] == level]
    if len(sub) <= n:
        return sub
    return sub.iloc[np.linspace(0, len(sub) - 1, n).round().astype(int)]

chosen = pd.concat([pick("high", 13), pick("medium", 14), pick("low", 18)]).sort_values("date")

out = pathlib.Path("web/public/sun")
out.mkdir(parents=True, exist_ok=True)
items = []
for _, r in chosen.iterrows():
    d = r["date"].strftime("%Y-%m-%d")
    path = f"data/images/{d}.png"
    res = find_spots(path)
    img = cv2.imread(path)
    for x, y, w, h in res["boxes"]:
        cv2.rectangle(img, (x - 6, y - 6), (x + w + 6, y + h + 6), (0, 200, 255), 3)
    img = cv2.resize(img, (512, 512), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(out / f"{d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 82])
    spots, groups = int(r["spots"]), int(r["groups"])
    items.append({"date": d, "img": f"/sun/{d}.jpg", "spots": spots, "groups": groups,
                  "calibrated": cal["w_spots"] * spots + cal["w_groups"] * groups + cal["intercept"],
                  "official": int(r["sn"]), "risk": r["level"], "score": float(r["score"]),
                  "mx_prev24": int(r["mx_prev24"]), "next_flare": bool(r["next_flare"])})

(out / "manifest.json").write_text(json.dumps(items, indent=1))
print(pd.Series([i["risk"] for i in items]).value_counts())
print("images saved:", len(items))