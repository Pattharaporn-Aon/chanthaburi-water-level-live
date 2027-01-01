"""Fetch recent water levels (m above mean sea level) from ThaiWater and check them.

Writes data/latest.json, adds new values to data/levels/ and one line per station to data/checks/.
Uses only the Python standard library. Exit code 1 means that no station could be fetched.
"""
import csv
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
DAYS_BACK = 7  # long enough to see values that ThaiWater fills in late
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


def plausible(rows, station, now):
    return [(t, float(v)) for t, v in rows if v is not None and station["min_m"] <= float(v) <= station["max_m"] and t <= now]


def check(good, rejected, now):
    """Describe how complete and how late the plausible values are."""
    if not good:
        return {"status": "no_data", "rejected": rejected}
    t, v = max(good)
    age = round((now - t).total_seconds() / 60)
    hours = len({(now - x) // timedelta(hours=1) for x, _ in good if now - x < timedelta(hours=24)})
    return {"status": "late" if age > LATE_MINUTES else "ok", "time": t.isoformat(), "level_m": v,
            "age_minutes": age, "hours_with_data_last_24h": hours, "rejected": rejected}


def save_levels(folder, code, good, now):
    """Add values to one file per station and month. Return how many were new and how many were revised.

    first_seen is when this program first saw the value, so late filling can be measured.
    A value that ThaiWater changes later replaces the old one and gets a revised_at time.
    """
    seen, added, revised = now.strftime("%Y-%m-%d %H:%M"), 0, 0
    months = {}
    for t, v in good:
        months.setdefault(t.strftime("%Y-%m"), []).append((t.strftime("%Y-%m-%d %H:%M"), v))
    folder.mkdir(parents=True, exist_ok=True)
    for month, values in months.items():
        path = folder / f"{code}_{month}.csv"
        table = {}
        if path.exists():
            with open(path, newline="", encoding="utf-8") as f:
                table = {x["datetime_ict"]: x for x in csv.DictReader(f)}
        changed = False
        for t, v in values:
            if t not in table:
                table[t] = {"datetime_ict": t, "level_m": v, "first_seen": seen, "revised_at": ""}
                added, changed = added + 1, True
            elif float(table[t]["level_m"]) != v:
                table[t].update(level_m=v, revised_at=seen)
                revised, changed = revised + 1, True
        if changed:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, ["datetime_ict", "level_m", "first_seen", "revised_at"], lineterminator="\n")
                w.writeheader()
                w.writerows(table[t] for t in sorted(table))
    return added, revised


def save_checks(folder, stations, now):
    """Add one line per station to the monthly log of runs."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{now:%Y-%m}.csv"
    names = ["status", "time", "level_m", "age_minutes", "hours_with_data_last_24h", "rejected", "new_values", "revised_values"]
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(["checked_at", "station"] + names)
        for code, s in stations.items():
            w.writerow([now.strftime("%Y-%m-%d %H:%M"), code] + [s.get(n, "") for n in names])


def main():
    now = datetime.now(ICT)
    stations = json.loads((ROOT / "stations.json").read_text(encoding="utf-8"))

    def read(item):
        code, station = item
        try:
            rows = fetch(station["thaiwater_id"], now)
        except RuntimeError as e:
            return {"status": "fetch_failed", "error": str(e)}
        good = plausible(rows, station, now)
        s = check(good, sum(v is not None for _, v in rows) - len(good), now)
        s["new_values"], s["revised_values"] = save_levels(ROOT / "data" / "levels", code, good, now)
        return s

    with ThreadPoolExecutor(3) as pool:
        result = {"checked_at": now.isoformat(timespec="seconds"), "stations": dict(zip(stations, pool.map(read, stations.items())))}
    out = ROOT / "data" / "latest.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    save_checks(ROOT / "data" / "checks", result["stations"], now)

    lines = ["| Station | Status | Time (ICT) | Level (m) | Age (min) | Hours with data, last 24 h | New values |", "|---|---|---|---|---|---|---|"]
    for code, s in result["stations"].items():
        lines.append(f"| {code} | {s['status']} | {s.get('time', '-')[:16]} | {s.get('level_m', '-')} | {s.get('age_minutes', '-')} | {s.get('hours_with_data_last_24h', '-')} | {s.get('new_values', '-')} |")
    lines += [f"\n{code}: {s['error']}" for code, s in result["stations"].items() if "error" in s]
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return all(s["status"] == "fetch_failed" for s in result["stations"].values())


if __name__ == "__main__":
    sys.exit(main())
