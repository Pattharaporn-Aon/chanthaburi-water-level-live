"""Collect hourly rain (mm) upstream of Z.13 and Z.14 from ThaiWater into data/rain/.

ThaiWater gives hourly rain only from the start of yesterday, so this must run at least once a day.
Values are kept as received, without quality control. Uses only the Python standard library.
Exit code 1 means that no station could be fetched.
"""
import csv
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICT = timezone(timedelta(hours=7))
URL = "https://api-v3.thaiwater.net/api/v1/thaiwater30/public/rain_24h_graph?station_id={}"
FIELDS = ["datetime_ict", "station_id", "rain_mm", "first_seen", "revised_at"]


def fetch(station_id):
    """Return {time: mm} for the hours that have a value."""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(URL.format(station_id), timeout=30) as r:
                rows = json.load(r)["data"] or []
            return {x["rainfall_datetime"][:16]: float(x["rainfall_value"]) for x in rows if x["rainfall_value"] is not None}
        except Exception as e:
            error = e
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"{type(error).__name__}: {error}")


def save(folder, rain, seen):
    """Merge {station: {time: mm}} into one file per month. Return how many values were new and revised."""
    folder.mkdir(parents=True, exist_ok=True)
    months, added, revised = {}, 0, 0
    for station, values in rain.items():
        for t, v in values.items():
            if t <= seen:
                months.setdefault(t[:7], []).append((t, station, v))
    for month, values in months.items():
        path, table, changed = folder / f"rain_{month}.csv", {}, False
        if path.exists():
            with open(path, newline="", encoding="utf-8") as f:
                table = {(x["datetime_ict"], x["station_id"]): x for x in csv.DictReader(f)}
        for t, station, v in values:
            old = table.get((t, station))
            if old is None:
                table[t, station] = dict(zip(FIELDS, [t, station, v, seen, ""]))
                added, changed = added + 1, True
            elif float(old["rain_mm"]) != v:
                old.update(rain_mm=v, revised_at=seen)
                revised, changed = revised + 1, True
        if changed:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, FIELDS, lineterminator="\n")
                w.writeheader()
                w.writerows(table[k] for k in sorted(table))
    return added, revised


def main():
    stations = json.loads((ROOT / "rain_stations.json").read_text(encoding="utf-8"))

    def read(code):
        try:
            return fetch(code)
        except RuntimeError as e:
            print(f"{code}: {e}")
            return None

    with ThreadPoolExecutor(3) as pool:
        rain = {c: r for c, r in zip(stations, pool.map(read, stations)) if r is not None}
    added, revised = save(ROOT / "data" / "rain", rain, datetime.now(ICT).strftime("%Y-%m-%d %H:%M"))
    for c, r in rain.items():
        print(f"{stations[c]['gauge']} {c} {stations[c]['name_th']}: {len(r)} h, {sum(r.values()):.1f} mm, last {max(r, default='-')}")
    print(f"{len(rain)}/{len(stations)} stations, {added} new, {revised} revised")
    return not rain


if __name__ == "__main__":
    sys.exit(main())
