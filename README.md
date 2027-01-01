# Chanthaburi water level, live data

Fetches recent water levels for Chanthaburi town and two upstream gauges from ThaiWater, as the base for a web page with live levels and, later, experimental forecasts.

**This is a research prototype. It is not a flood warning system.**

## Status

- [x] Fetch and check three stations, started by hand
- [ ] Run every hour and keep a history
- [ ] Web page with the latest levels
- [ ] Experimental 12 h and 24 h forecasts

## Files

| File | What it does |
|---|---|
| `stations.json` | Station list and the range of plausible levels |
| `src/fetch.py` | Fetches, checks and writes `data/latest.json` |
| `.github/workflows/fetch.yml` | Runs the script on GitHub |

## Run

On GitHub, open **Actions**, choose **Fetch water levels**, then **Run workflow**. The result is a table on the run's page; the file is not saved to the repository yet.

On a computer with Python 3.9 or later:

```
python3 src/fetch.py
```

Status `ok` means the latest value is at most 120 minutes old, `late` means it is older, `no_data` means no plausible value in the last three days, and `fetch_failed` means the service could not be read.

## Data source

Water levels come from [ThaiWater](https://www.thaiwater.net), Hydro-Informatics Institute (HII). Z.13 and Z.14 are Royal Irrigation Department stations. The data belong to their owners.

The forecasting study is kept separately in [chanthaburi-water-level-forecast](https://github.com/Pattharaporn-Aon/chanthaburi-water-level-forecast).
