"""Experimental 12 h forecast of the hourly level at CHN001, from the files in data/levels. Needs numpy.

Four Gaussian process models, chosen for every hour:
  wet_gauges  both gauges have a reading at most 3 h old, in May to October or when a gauge or the town is higher than usual in the dry season
  wet_town    May to October otherwise, and in the dry season when the town is higher than the dry models have seen
  dry_gauges  November to April, with the 24 h mean of both gauges
  dry_town    November to April without gauge readings for a day
All use the tide at Tha Chalaep calculated from 12 harmonic constants in model/common.npz; no reading from there is needed.
Each forecast is written once to data/forecasts/YYYY-MM.csv and never changed, so it can be checked later.
The newest ones go to data/forecast.json for the web page, with the last 7 days of forecasts beside the measured level.
Hours with no stored forecast are calculated afterwards by the same model from the levels up to that hour, and marked so.
Not a flood warning.
"""
import csv
import json
import sys
from datetime import datetime, timedelta, timezone
from math import erf, sqrt
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
ICT = timezone(timedelta(hours=7))
LEAD, BANK, FRESH = 12, 3.25, 3
MODELS = ROOT / "model"
HOUR = timedelta(hours=1)
NAN = float("nan")
# values that mean a sensor fault, as in the paper
FAULT = {"CHN001": lambda v: round(v, 2) == 4.67 or v > 4.5 or v < -2, "Z13": lambda v: round(v, 2) == 6.30,
         "Z14": lambda v: round(v, 2) == 5.40 or v > 20}


def hourly(code, start, now):
    """Median of each hour. The town's newest hour counts only when it is complete, or two hours old."""
    groups = {}
    for path in sorted((ROOT / "data" / "levels").glob(f"{code}_*.csv")):
        with open(path, newline="", encoding="utf-8") as f:
            for x in csv.DictReader(f):
                t, v = datetime.strptime(x["datetime_ict"], "%Y-%m-%d %H:%M"), float(x["level_m"])
                if not FAULT[code](v):
                    groups.setdefault(t.replace(minute=0), []).append(v)
    n = int((now.replace(minute=0, second=0, microsecond=0) - start) / HOUR) + 1
    out = np.full(n, NAN)
    for t, v in groups.items():
        i = int((t - start) / HOUR)
        if 0 <= i < n and (code != "CHN001" or len(v) >= 6 or now - t >= 3 * HOUR):
            out[i] = np.median(v)
    return out


def rolling(x, width, least):
    out = np.full(len(x), NAN)
    for i in range(len(x)):
        w = x[max(0, i - width + 1):i + 1]
        w = w[~np.isnan(w)]
        if len(w) >= least:
            out[i] = w.mean()
    return out


def lag(x, h):
    return np.r_[np.full(min(h, len(x)), NAN), x[:max(0, len(x) - h)]]


def tide(common, start, n):
    h = (start - datetime(2019, 1, 1)) / HOUR + np.arange(n)
    return np.column_stack([np.ones(n)] + [f(2 * np.pi * h / p) for p in common["periods"] for f in (np.cos, np.sin)]) @ common["tide"]


def fill_gauge(common, name, x, start):
    """Continue the paper's gap filling from its saved state: earlier readings only, at most 24 h after the last one."""
    A, Q = np.eye(10), np.zeros((10, 10))
    A[:4, :4], Q[:4, :4] = common[name + "_A"], common[name + "_Q"]
    m, P, since, r = common[name + "_m"].copy(), common[name + "_P"].copy(), int(common[name + "_since"]), float(common[name + "_r"])
    out = np.full(len(x), NAN)
    t0 = (start - datetime(2019, 1, 1)) / HOUR
    for i, v in enumerate(x):
        y = (t0 + i) / 8766.0
        w = 2 * np.pi * y
        h = np.array([1, 0, 1, 0, 1, y - 3, np.sin(w), np.cos(w), np.sin(2 * w), np.cos(2 * w)])
        m, P = A @ m, A @ P @ A.T + Q
        if np.isnan(v):
            since += 1
            if since <= 24:
                out[i] = h @ m
        else:
            g = P @ h / (h @ P @ h + r)
            m, P, since, out[i] = m + g * (v - h @ m), P - np.outer(g, P @ h), 0, v
    return out


def features(common, city, gauges, start):
    city = np.round(city, 4)
    n, past = len(city), np.round(rolling(city, 25, 20), 4)
    wave = tide(common, start, n + LEAD + 2)
    f = {"city": city, "city_past": past, "c_dev": city - past, "trend": past - lag(past, 12), "surge2": rolling(city - wave[:n], 25, 20),
         "tide2": wave[:n], "tide_f": wave[LEAD:LEAD + n], "tide_f1": wave[LEAD - 2:LEAD - 2 + n], "tide_f2": wave[LEAD + 2:LEAD + 2 + n]}
    for h in (1, 2, 3, 6, 12, 24):
        f[f"c_d{h}"] = city - lag(city, h)
    for name, x in gauges.items():
        z = fill_gauge(common, name, x, start)
        f[name + "_0"], f[name + "_m24"] = z, rolling(z, 24, 12)
        for h in (3, 6, 12, 24):
            f[f"{name}_d{h}"] = z - lag(z, h)
    return f


def predict(model, f, rows):
    """Mean and standard deviation of the level 12 h after each row."""
    dot_c, dot_s, mat_c, mat_l, noise, alpha = model["kernel"]

    def k(a, b):
        d = np.sqrt(np.maximum((a ** 2).sum(1)[:, None] + (b ** 2).sum(1)[None] - 2 * a @ b.T, 0)) * sqrt(3) / mat_l
        return dot_c * (dot_s ** 2 + a @ b.T) + mat_c * (1 + d) * np.exp(-d)

    x = np.column_stack([f[str(c)][rows] for c in model["names"]])
    x = (np.where(np.isnan(x), model["fill"], x) - model["mean"]) / model["scale"]
    X = model["X"]
    K = k(X, X)
    K[np.diag_indices(len(X))] = dot_c * (dot_s ** 2 + (X ** 2).sum(1)) + mat_c + noise + alpha
    ks = k(x, X)
    s = np.linalg.solve(K, np.column_stack([model["y"], ks.T]))
    var = dot_c * (dot_s ** 2 + (x ** 2).sum(1)) + mat_c + noise - (ks * s[:, 1:].T).sum(1)
    return ks @ s[:, 0] * model["y_std"] + model["y_mean"] + f["city_past"][rows], np.sqrt(np.maximum(var, 1e-9)) * model["y_std"] * model["sd_factor"]


def gauge_age(x, i):
    """Hours since the last reading at row i."""
    seen = np.flatnonzero(~np.isnan(x[:i + 1]))
    return i - int(seen[-1]) if len(seen) else None


def choose(t, past, ages, levels, means, dry_max, high):
    fresh = all(a is not None and a <= FRESH for a in ages)
    if t.month in (11, 12, 1, 2, 3, 4) and past <= dry_max:
        if fresh and any(v > h for v, h in zip(levels, high)):
            return "wet_gauges"
        return "dry_town" if any(np.isnan(means)) else "dry_gauges"
    return "wet_gauges" if fresh else "wet_town"


def load(name, folder):
    with np.load(folder / f"{name}.npz") as z:
        return {k: z[k] for k in z.files}


def run(city, gauges, start, rows, folder=MODELS):
    """Forecast from the given rows of the hourly table. Rows without a town level are left out."""
    common = load("common", folder)
    models = {"dry_gauges": load("dry_gauges", folder)}
    f = features(common, city, gauges, start)
    plan = {}
    for i in rows:
        if not np.isnan(f["city"][i]) and not np.isnan(f["city_past"][i]):
            ages = [gauge_age(x, i) for x in gauges.values()]
            plan[i] = (choose(start + i * HOUR, f["city_past"][i], ages, [f[g + "_0"][i] for g in gauges], [f[g + "_m24"][i] for g in gauges],
                              float(models["dry_gauges"]["past_max"]), models["dry_gauges"]["gauge_high"]), ages)
    out = []
    for name in sorted({p[0] for p in plan.values()}):
        idx = [i for i in plan if plan[i][0] == name]
        mean, sd = predict(models.get(name) or load(name, folder), f, idx)
        for i, m, s in zip(idx, mean, sd):
            t = start + i * HOUR
            out.append({"issued_from": t, "target": t + LEAD * HOUR, "mean_m": float(m), "sd_m": float(s),
                        "p_bank": 0.5 * (1 - erf((BANK - m) / s / sqrt(2))), "model": name, "z13_age_h": plan[i][1][0], "z14_age_h": plan[i][1][1]})
    return sorted(out, key=lambda x: x["target"])


def gauges_ahead(gauges, start):
    """Each gauge continued for the 24 h after its last reading."""
    common, out = load("common", MODELS), {}
    for name, x in gauges.items():
        seen = np.flatnonzero(~np.isnan(x))
        if len(seen):
            i = int(seen[-1])
            z = fill_gauge(common, name, np.r_[x[:i + 1], np.full(24, NAN)], start)
            out[name.upper()] = [{"target": (start + k * HOUR).strftime("%Y-%m-%d %H:%M"), "mean_m": round(float(z[k]), 3)} for k in range(i + 1, i + 25)]
    return out


def check(city, gauges, start, log, days=7):
    """Forecast and measured level for every hour of the last days that has both."""
    first = max(0, len(city) - days * 24 - LEAD)
    rows = [i for i in range(first, len(city) - LEAD) if not np.isnan(city[i + LEAD])]
    stamp = lambda i: (start + i * HOUR).strftime("%Y-%m-%d %H:%M")
    late = {x["issued_from"].strftime("%Y-%m-%d %H:%M"): x for x in run(city, gauges, start, [i for i in rows if stamp(i) not in log])}
    out = []
    for i in rows:
        x = log.get(stamp(i)) or late.get(stamp(i))
        if x:
            out.append({"target": stamp(i + LEAD), "mean_m": round(float(x["mean_m"]), 3), "sd_m": round(float(x["sd_m"]), 3),
                        "measured_m": round(float(city[i + LEAD]), 3), "stored": stamp(i) in log})
    return out


def main():
    now = datetime.now(ICT).replace(tzinfo=None)
    with np.load(MODELS / "common.npz") as z:
        start = datetime.strptime(str(z["state_time"]), "%Y-%m-%d %H:%M:%S") + HOUR
    city = hourly("CHN001", start, now)
    gauges = {"z13": hourly("Z13", start, now), "z14": hourly("Z14", start, now)}
    folder = ROOT / "data" / "forecasts"
    folder.mkdir(parents=True, exist_ok=True)
    log = {}
    for path in sorted(folder.glob("*.csv"))[-2:]:
        with open(path, newline="", encoding="utf-8") as f:
            log.update({x["issued_from"]: x for x in csv.DictReader(f)})
    stamp = lambda t: t.strftime("%Y-%m-%d %H:%M")
    # only forecasts whose target is still ahead
    rows = [i for i in range(max(0, len(city) - LEAD), len(city)) if stamp(start + i * HOUR) not in log]
    for x in run(city, gauges, start, rows) if rows else []:
        x = {"issued_from": stamp(x["issued_from"]), "target": stamp(x["target"]), "mean_m": f"{x['mean_m']:.3f}", "sd_m": f"{x['sd_m']:.3f}", "p_bank": f"{x['p_bank']:.4f}",
             "model": x["model"], "z13_age_h": "" if x["z13_age_h"] is None else x["z13_age_h"], "z14_age_h": "" if x["z14_age_h"] is None else x["z14_age_h"], "made_at": stamp(now)}
        path = folder / f"{x['issued_from'][:7]}.csv"
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, list(x), lineterminator="\n")
            if new:
                w.writeheader()
            w.writerow(x)
        log[x["issued_from"]] = x
    recent = [x for _, x in sorted(log.items()) if datetime.strptime(x["target"], "%Y-%m-%d %H:%M") > now - 7 * 24 * HOUR]
    out = [{k: (v if k in ("issued_from", "target", "model", "made_at") else None if v == "" else float(v)) for k, v in x.items()} for x in recent]
    (ROOT / "data" / "forecast.json").write_text(json.dumps({"lead_h": LEAD, "bank_m": BANK, "updated_at": now.isoformat(timespec="seconds") + "+07:00", "forecasts": out,
                                                            "gauges": gauges_ahead(gauges, start), "checked": check(city, gauges, start, log)}, indent=1) + "\n", encoding="utf-8")
    print(f"forecast: {len(rows)} hours checked, newest", out[-1] if out else None)


if __name__ == "__main__":
    sys.exit(main())
