# Chanthaburi water level, live data

Fetches recent water levels for Chanthaburi town and two upstream gauges from ThaiWater, as the base for a web page with live levels and experimental forecasts.

**This is a research prototype. It is not a flood warning system.**

## Status

- [x] Fetch and check three stations
- [x] Run automatically and keep a history
- [x] Web page with the latest levels, on your own computer
- [x] Web page with the latest levels online: https://pattharaporn-aon.github.io/chanthaburi-water-level-live/site/
- [x] Experimental 12 h forecast, online and on your own computer
- [x] Calculated tide at the river mouth (Tha Chalaep)
- [ ] Upstream rain as a model input (hourly values are being collected since 2027-01-01)
- [ ] 24 h forecast (not reliable enough in the tests)

## Files

| File | What it does |
|---|---|
| `stations.json` | Station list and the range of plausible levels |
| `src/fetch.py` | Fetches, checks and stores the levels |
| `src/rain.py`, `rain_stations.json` | Collects hourly rain upstream of Z.13 and Z.14; not used by the models yet |
| `data/rain/rain_YYYY-MM.csv` | Hourly rain (mm) as received, without quality control |
| `src/forecast.py` | 12 h forecast; needs `numpy` |
| `model/` | The trained models (numbers only) |
| `data/forecasts/YYYY-MM.csv` | Every forecast, written once and never changed |
| `data/forecast.json` | The newest forecasts, for the web page |
| `site/` | The web page; it reads `stations.json` and `data/` |
| `site/tide_harmonic.json` | Tide constants for Tha Chalaep |
| `site/storm_map.json` | Coastline and four past storm tracks for the storm map (edited from the RSMC Tokyo best track, Japan Meteorological Agency, and Natural Earth) |
| `src/serve.py` | Shows the page on your own computer |
| `.github/workflows/fetch.yml` | Fetches and forecasts on GitHub, planned for every 20 minutes; GitHub may start late or skip runs |
| `data/latest.json` | Latest value and state of each station |
| `data/levels/STATION_YYYY-MM.csv` | Every plausible level, with the time it was first seen |
| `data/checks/YYYY-MM.csv` | One line per station and run: state, delay, number of new values |

Each run reads the last seven days again, so values that ThaiWater fills in late are still stored. A large gap between `datetime_ict` and `first_seen` shows late filling. All rows from the first run carry the same `first_seen`, so delays can only be judged for later data. If ThaiWater changes a value, the new one is kept and `revised_at` is set. Values outside the range in `stations.json` are counted as `rejected` and not stored.

## Run

On GitHub, open **Actions**, choose **Fetch water levels**, then **Run workflow**. The result is a table on the run's page and new rows in `data/`. To stop the automatic runs, open the **...** menu on the same page and choose **Disable workflow**.

On a computer with Python 3.9 or later:

```
python3 src/fetch.py
```

Status `ok` means the latest value is at most 120 minutes old, `late` means it is older, `no_data` means no plausible value in the last seven days, and `fetch_failed` means the service could not be read.

## See the page on your own computer

On a Mac, double-click `start.command`, or run:

```
python3 src/serve.py
```

If a copy downloaded from GitHub does not open with a double-click, use the command instead. It opens http://127.0.0.1:8770/site/, fetches from ThaiWater every 10 minutes and stops with Control-C. Only your own computer can open this address.

## The 12 h forecast

Gaussian process models trained on 2021 to 2026, without ERA5-Land. The tide comes from 12 harmonic constants for Tha Chalaep, so no live reading from there is needed. Errors are root mean square errors in 2025 and 2026 of models trained on earlier years.

| Model | Used when | Error |
|---|---|---|
| `wet_gauges` | Both gauges read within 3 h, in May to October or when a gauge is above its usual dry-season range | 0.15 m |
| `wet_town` | May to October otherwise, or when the town level is above the dry-season range | 0.17 m |
| `dry_gauges` | November to April, with the 24 h mean of both gauges | 0.11 m |
| `dry_town` | November to April without gauge readings for a day | 0.11 m |

In the dry season the gauges do not lower the error (0.111 m with them, 0.109 m without). They are used so that a rise upstream can change the forecast before the town level reacts.

Each gauge is also continued for 24 h after its last reading, for the picture on the page. At 12 h the error in 2025 and 2026 was 0.05 m (dry season) and 0.38 m (wet season) at Z.13, and 0.14 and 0.77 m at Z.14.

The page also compares the last 7 days of forecasts with the levels measured 12 h later (`checked` in `data/forecast.json`). Hours without a stored forecast are calculated afterwards with the current model from the earlier levels only, and are marked `"stored": false`.

The test years hold only one flood above bank level, so no warning threshold has been set. The page hides a forecast that is based on data more than 4 h old. Without `numpy` the page still shows the measured levels.

## Data source

Water levels come from [ThaiWater](https://www.thaiwater.net), Hydro-Informatics Institute (HII). Z.13 and Z.14 are Royal Irrigation Department stations. Rain also comes from ThaiWater, from stations of HII, the Department of Water Resources, the Royal Irrigation Department and the Friends in Need (of "Pa") Volunteers Foundation. The tide constants were fitted to hourly levels of the [Marine Department](http://hydro.md.go.th/MD/Station?code=MD15) at Tha Chalaep, May 2019 to December 2026; the measured levels are not included here. The data belong to their owners.

The forecasting study is kept separately in [chanthaburi-water-level-forecast](https://github.com/Pattharaporn-Aon/chanthaburi-water-level-forecast).
