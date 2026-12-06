# How Reliable Is Vilnius Public Transport?

*Work in progress: data collection runs until about 14 December 2026.*

**Question:** How punctual are Vilnius buses and trolleybuses, how often do
they bunch together, and where and when do they slow down?

The project has two parts:

1. **Analysis**: scripts that turn a week of saved live vehicle positions into
   statistics, figures and a fit (`scripts/`, results in `results/`).
2. **Dashboard**: a Streamlit app with a live map of every vehicle and its
   delay, plus the results of the analysis (`dashboard/app.py`).

## Data

| Source | What it is | Saved to |
|---|---|---|
| [gps_full.txt](https://www.stops.lt/vilnius/gps_full.txt) | Live position of every vehicle: route, speed, delay against the timetable, gap to the vehicle ahead and behind | `data/raw/gps/gps_YYYY-MM-DD.txt.gz` |
| [gtfs.zip](https://www.stops.lt/vilnius/vilnius/gtfs.zip) | Timetable in the standard GTFS format: routes, trips, stops, stop times | `data/raw/gtfs/gtfs_YYYY-MM-DD.zip` |

The live feed only shows the present moment and cannot be downloaded again
later, so `scripts/collect.py` saved it once a minute. Each daily file holds
the snapshots exactly as received, each one after a line
`#FETCHED_AT_UTC=<time of download>`. Files in `data/raw/` are never edited.

## How to run

Requirements: [Miniforge](https://github.com/conda-forge/miniforge) (conda) and
Git Bash on Windows, or any terminal on macOS/Linux.

```bash
git clone https://github.com/qathh/2026_FF_Student_Projects.git
cd 2026_FF_Student_Projects/Jokubas_Jurgaitis
conda env create -f environment.yml
conda activate vilnius-transport

bash rebuild.sh                   # data/processed/ and results/ from data/raw/
streamlit run dashboard/app.py    # opens the dashboard in the browser
```

`rebuild.sh` runs these steps in order:

| Step | Script | Output |
|---|---|---|
| 1 | `scripts/clean.py` | `data/processed/positions.csv.gz`, `results/data_quality.json` |
| 2 | `scripts/timetable.py` | `data/processed/scheduled_trips.csv`, `shapes.csv`, `terminals.csv` |
| 3 | `scripts/analyse.py` | `results/*.csv`, `results/fit.json` |
| 4 | `scripts/plot.py` | `results/figures/*.png` |
| 5 | `scripts/report.py` | `results/summary.md` |
| 6 | `tests/` (pytest) | checks of the scripts |

To collect new data: `python scripts/collect.py` (stop with `Ctrl+C`).
All settings (on-time window, bunching thresholds, grid size, ...) are in
`config.json`.

## Methods (short)

- **On time** = between 1 min early and 3 min late (`config.json`).
- **Delay** comes from the feed. Checked against the GTFS timetable for
  vehicles standing at a stop: 96% agree within 60 s.
- **Means and standard errors** are taken over trips, not over single
  readings, because readings of the same trip are not independent.
- **Bunching**: gap to the vehicle ahead ÷ the gap planned in the timetable.
  Below 0.5 = bunched, above 1.5 = big gap. Only routes running at least
  every 30 min.
- **Speed**: distance ÷ time between two readings of the same vehicle on the
  same trip, so stops and traffic lights count. End stations, where vehicles
  wait between trips, are left out.
- **Fit**: weighted least-squares straight line of mean delay against minutes
  since the trip started, with χ² and pulls (Lecture 9).

## Results

See `results/summary.md` and `results/figures/`. *(To be completed when the
data collection ends.)*
