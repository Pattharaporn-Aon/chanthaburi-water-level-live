"""Fetch recent water levels (m above mean sea level) from ThaiWater and check them.

Writes data/latest.json. Uses only the Python standard library.
Exit code 1 means that at least one station could not be fetched.
"""
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICT = timezone(timedelta(hours=7))
DAYS_BACK = 3
LATE_MINUTES = 120
URL = ("https://api-v3.thaiwater.net/api/v1/thaiwater30/public/waterlevel_graph"
       "?station_type=tele_waterlevel&station_id={}&start_date={}&end_date={}%2023:59")


def fetch(station_id, now):
    """Return [(datetime, value or None)] for the last DAYS_BACK days."""
    url = URL.format(station_id, (now - timedelta(days=DAYS_BACK)).date(), now.date())
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                rows = json.load(r)["data"]["graph_data"]
            return [(datetime.strptime(x["datetime"], "%Y-%m-%d %H:%M").replace(tzinfo=ICT), x["value"]) for x in rows]
        except Exception as e:
            error = e
            if attempt < 2:
                time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{type(error).__name__}: {error}")


def check(rows, station, now):
    """Keep plausible values and describe how complete and how late they are."""
    good = [(t, float(v)) for t, v in rows if v is not None and station["min_m"] <= float(v) <= station["max_m"] and t <= now]
    rejected = sum(v is not None for _, v in rows) - len(good)
    if not good:
        return {"status": "no_data", "rejected": rejected}
    t, v = max(good)
    age = round((now - t).total_seconds() / 60)
    hours = len({(now - x) // timedelta(hours=1) for x, _ in good if now - x < timedelta(hours=24)})
    return {"status": "late" if age > LATE_MINUTES else "ok", "time": t.isoformat(), "level_m": v,
            "age_minutes": age, "hours_with_data_last_24h": hours, "rejected": rejected}


def main():
    now = datetime.now(ICT)
    stations = json.loads((ROOT / "stations.json").read_text(encoding="utf-8"))

    def read(station):
        try:
            return check(fetch(station["thaiwater_id"], now), station, now)
        except RuntimeError as e:
            return {"status": "fetch_failed", "error": str(e)}

    with ThreadPoolExecutor(3) as pool:
        result = {"checked_at": now.isoformat(timespec="seconds"), "stations": dict(zip(stations, pool.map(read, stations.values())))}
    out = ROOT / "data" / "latest.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["| Station | Status | Time (ICT) | Level (m) | Age (min) | Hours with data, last 24 h |", "|---|---|---|---|---|---|"]
    for code, s in result["stations"].items():
        lines.append(f"| {code} | {s['status']} | {s.get('time', '-')[:16]} | {s.get('level_m', '-')} | {s.get('age_minutes', '-')} | {s.get('hours_with_data_last_24h', '-')} |")
    lines += [f"\n{code}: {s['error']}" for code, s in result["stations"].items() if "error" in s]
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return any(s["status"] == "fetch_failed" for s in result["stations"].values())


if __name__ == "__main__":
    sys.exit(main())
