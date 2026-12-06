# Rebuild data/processed/ and results/ from data/raw/ with one command:
#     bash rebuild.sh
# (on Windows: in Git Bash, with the conda environment active)
set -e                       # the first failing step stops the rest
cd "$(dirname "$0")"         # run from this folder, wherever it was called from

python scripts/clean.py      # raw snapshots      -> data/processed/positions.csv.gz
python scripts/timetable.py  # GTFS timetable     -> data/processed/scheduled_trips.csv
python scripts/analyse.py    # statistics + fit   -> results/*.csv, results/fit.json
python scripts/plot.py       # figures            -> results/figures/*.png
python scripts/report.py     # headline numbers   -> results/summary.md
python -m pytest -q tests    # checks of the scripts
