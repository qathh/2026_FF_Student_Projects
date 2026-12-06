"""Collect live Vilnius public transport positions.

Downloads the live vehicle feed (gps_full.txt) from stops.lt every INTERVAL
seconds and appends it, exactly as received, to one gzip file per day:

    data/raw/gps/gps_YYYY-MM-DD.txt.gz

Each snapshot in the file starts with one marker line written by this script:

    #FETCHED_AT_UTC=2026-12-07T06:00:00+00:00

followed by the feed text unchanged. Nothing in data/raw/ is ever edited.

The GTFS timetable (gtfs.zip) is saved once per day to data/raw/gtfs/ when
its content has changed since the last saved copy.

Only the Python standard library is used, so this runs on any Python 3.9+.

Run (from the Jokubas_Jurgaitis folder):
    python scripts/collect.py
Stop with Ctrl+C. Run it again later and it continues where it left off.

Options (used by the scheduled GitHub Actions run, see README):
    --minutes N      stop by itself after N minutes
    --file-per-run   write this run's snapshots to their own file,
                     gps_YYYY-MM-DD_HHMM.txt.gz, named by the start time
"""

import argparse
import gzip
import hashlib
import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# Settings live in config.json so they are not hidden inside the code.
PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG = json.loads((PROJECT_DIR / "config.json").read_text(encoding="utf-8"))

GPS_URL = CONFIG["gps_url"]
GTFS_URL = CONFIG["gtfs_url"]
INTERVAL = CONFIG["collect_interval_seconds"]

GPS_DIR = PROJECT_DIR / "data" / "raw" / "gps"
GTFS_DIR = PROJECT_DIR / "data" / "raw" / "gtfs"


def download(url, timeout=30):
    """Return the bytes at url, or raise an error."""
    request = urllib.request.Request(url, headers={"User-Agent": "student-project/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def save_gps_snapshot(now_utc, run_name=None):
    """Download one snapshot of the live feed and append it to today's (or this run's) file."""
    data = download(GPS_URL)
    name = run_name or now_utc.astimezone().strftime("%Y-%m-%d")  # local (Vilnius) date
    path = GPS_DIR / f"gps_{name}.txt.gz"
    marker = f"#FETCHED_AT_UTC={now_utc.isoformat(timespec='seconds')}\n".encode()
    # "ab" appends a new gzip member; Python and pandas read the whole file as one.
    with gzip.open(path, "ab") as f:
        f.write(marker)
        f.write(data if data.endswith(b"\n") else data + b"\n")
    n_rows = data.count(b"\n") - 1  # minus the header line
    return path.name, n_rows


def save_gtfs_if_changed(now_utc):
    """Save gtfs.zip if it differs from the newest copy already saved."""
    data = download(GTFS_URL, timeout=120)
    digest = hashlib.sha256(data).hexdigest()
    saved = sorted(GTFS_DIR.glob("gtfs_*.zip"))
    if saved and hashlib.sha256(saved[-1].read_bytes()).hexdigest() == digest:
        return None
    path = GTFS_DIR / f"gtfs_{now_utc.astimezone().strftime('%Y-%m-%d')}.zip"
    path.write_bytes(data)
    return path.name


def main():
    parser = argparse.ArgumentParser(description="Save the live Vilnius transport feed.")
    parser.add_argument("--minutes", type=float, default=None, help="stop after this many minutes")
    parser.add_argument("--file-per-run", action="store_true", help="one output file per run")
    args = parser.parse_args()

    GPS_DIR.mkdir(parents=True, exist_ok=True)
    GTFS_DIR.mkdir(parents=True, exist_ok=True)
    run_name = datetime.now().astimezone().strftime("%Y-%m-%d_%H%M") if args.file_per_run else None
    end = time.monotonic() + args.minutes * 60 if args.minutes else None
    print(f"Saving to {GPS_DIR}")
    print(f"One snapshot every {INTERVAL} s. Stop with Ctrl+C.\n")

    last_gtfs_day = None
    while end is None or time.monotonic() < end:
        started = time.monotonic()
        now_utc = datetime.now(timezone.utc)
        local = now_utc.astimezone().strftime("%Y-%m-%d %H:%M:%S")

        if last_gtfs_day != now_utc.astimezone().date():
            try:
                name = save_gtfs_if_changed(now_utc)
                print(f"{local}  GTFS {'saved as ' + name if name else 'unchanged'}")
                last_gtfs_day = now_utc.astimezone().date()
            except Exception as error:  # network problems: try again next round
                print(f"{local}  GTFS download failed: {error}")

        try:
            name, n_rows = save_gps_snapshot(now_utc, run_name)
            print(f"{local}  {n_rows:4d} vehicles -> {name}")
        except Exception as error:
            print(f"{local}  GPS download failed: {error}")

        pause = INTERVAL - (time.monotonic() - started)
        if end is not None:
            pause = min(pause, end - time.monotonic())
        time.sleep(max(0, pause))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
