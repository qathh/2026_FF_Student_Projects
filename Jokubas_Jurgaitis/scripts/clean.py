"""Turn the raw snapshots in data/raw/gps/ into one clean table.

Input:  data/raw/gps/**/gps_*.txt.gz   (never edited; the laptop's files and,
        in data/raw/gps/cloud/, those collected by GitHub Actions)
Output: data/processed/positions.csv.gz
        results/data_quality.json   (how many rows each check removed)

Steps
1. Read every snapshot and add the time it was downloaded.
2. Rename columns to English, convert coordinates to degrees.
3. Give each reading a full date and time (the feed gives seconds since midnight).
4. Drop the same GPS reading seen again in a later snapshot (vehicles report
   every ~30-60 s, so a snapshot often repeats a reading from the one before).
5. Drop readings that fail a data-quality check (see QUALITY_CHECKS below).
"""

import gzip
import io
import json

import numpy as np
import pandas as pd

from common import CONFIG, GPS_COLUMNS, PROCESSED, RAW_GPS, RESULTS, TIMEZONE, VEHICLE_TYPES

MARKER = "#FETCHED_AT_UTC="
HEADER_START = "Transportas,"

# Rough box around Vilnius; positions outside it are GPS errors.
LAT_RANGE = (54.55, 54.85)
LON_RANGE = (25.0, 25.5)
MAX_SPEED_KMH = 100       # faster than any city bus can go
MAX_AGE_S = 300           # reading older than 5 min when downloaded: vehicle is not reporting
MAX_ABS_DELAY_S = 3600    # a delay of over an hour is a broken trip assignment, not a late bus


def read_raw_file(path):
    """Read one daily raw file into a DataFrame with a 'fetched_at' column."""
    lines_out = []
    header = None
    fetched = None
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith(MARKER):
                fetched = line[len(MARKER):].strip()
            elif line.startswith(HEADER_START):
                header = header or "fetched_at," + line.rstrip("\n")
            elif line.strip():
                lines_out.append(fetched + "," + line.rstrip("\n"))
    if header is None:
        return pd.DataFrame()
    text = header + "\n" + "\n".join(lines_out)
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)


def tidy(raw):
    """Rename, convert types and add a full timestamp to each reading."""
    df = raw.rename(columns=GPS_COLUMNS)
    df = df[["fetched_at"] + list(GPS_COLUMNS.values())].copy()

    df["vehicle_type"] = df["vehicle_type"].map(VEHICLE_TYPES).fillna(df["vehicle_type"])
    numeric = ["lon", "lat", "speed_kmh", "heading_deg", "trip_start_min", "delay_s",
               "measured_s", "gap_ahead_s", "gap_behind_s"]
    for col in numeric:
        df[col] = pd.to_numeric(df[col].replace("", np.nan), errors="coerce")
    for col in ["trip_id", "gtfs_trip_id"]:
        df[col] = df[col].replace("", pd.NA)

    # The feed gives coordinates as integers: degrees times one million.
    df["lon"] = df["lon"] / 1e6
    df["lat"] = df["lat"] / 1e6

    # measured_s counts seconds since local midnight. Attach it to the local
    # date of the download; a reading from just before midnight that was
    # downloaded just after belongs to the day before.
    fetched_local = pd.to_datetime(df["fetched_at"], utc=True).dt.tz_convert(TIMEZONE)
    midnight = fetched_local.dt.normalize()
    measured = midnight + pd.to_timedelta(df["measured_s"], unit="s")
    measured = measured.where(measured <= fetched_local + pd.Timedelta(hours=1),
                              measured - pd.Timedelta(days=1))
    df["fetched_at"] = fetched_local
    df["measured_at"] = measured
    df["age_s"] = (fetched_local - measured).dt.total_seconds()
    return df


def add_flags(df):
    """Columns used by the analysis: in service, on time, date, hour, weekday."""
    # A vehicle is "in service" when it runs a timetabled trip, and the trip has started
    # (before the start it waits at the terminus with speed 0, which would bias speeds).
    minutes_now = df["measured_at"].dt.hour * 60 + df["measured_at"].dt.minute
    df["in_service"] = df["trip_id"].notna() & (minutes_now >= df["trip_start_min"])

    lo, hi = CONFIG["on_time_window_seconds"]
    df["on_time"] = df["delay_s"].between(lo, hi).where(df["delay_s"].notna())

    df["date"] = df["measured_at"].dt.date.astype(str)
    df["hour"] = df["measured_at"].dt.hour
    df["weekday"] = df["measured_at"].dt.dayofweek < 5
    return df


def parse_feed(text, fetched_at_utc):
    """One downloaded feed (text) -> tidy table. Used by the dashboard's live tab."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    body = "\n".join(["fetched_at," + lines[0]] + [f"{fetched_at_utc}," + ln for ln in lines[1:]])
    raw = pd.read_csv(io.StringIO(body), dtype=str, keep_default_na=False)
    return add_flags(tidy(raw))


QUALITY_CHECKS = {
    "position outside Vilnius": lambda d: ~(d["lat"].between(*LAT_RANGE) & d["lon"].between(*LON_RANGE)),
    f"speed above {MAX_SPEED_KMH} km/h": lambda d: d["speed_kmh"] > MAX_SPEED_KMH,
    f"reading older than {MAX_AGE_S} s when downloaded": lambda d: d["age_s"] > MAX_AGE_S,
    "reading time in the future": lambda d: d["age_s"] < -120,
}


def main():
    files = sorted(RAW_GPS.rglob("gps_*.txt.gz"))
    if not files:
        raise SystemExit(f"No raw files in {RAW_GPS}. Run scripts/collect.py first.")

    df = tidy(pd.concat([read_raw_file(p) for p in files], ignore_index=True))
    report = {"raw_files": len(files), "rows_in_snapshots": len(df)}

    # 4. The same reading (same vehicle, same measurement time) in several snapshots,
    #    or saved both by the laptop and by GitHub Actions.
    df = df.sort_values("fetched_at").drop_duplicates(["vehicle_id", "measured_at"], keep="first")
    report["unique_readings"] = len(df)

    # 5. Quality checks, applied one after the other; count what each removes.
    report["removed"] = {}
    for name, is_bad in QUALITY_CHECKS.items():
        bad = is_bad(df)
        report["removed"][name] = int(bad.sum())
        df = df[~bad]

    # Delays over an hour are kept as rows (position and speed are fine) but blanked.
    absurd = df["delay_s"].abs() > MAX_ABS_DELAY_S
    report["delays_blanked_over_1h"] = int(absurd.sum())
    df.loc[absurd, "delay_s"] = np.nan

    df = add_flags(df).drop(columns=["age_s"]).sort_values(["vehicle_id", "measured_at"])

    report["clean_readings"] = len(df)
    report["readings_in_service"] = int(df["in_service"].sum())
    report["vehicles"] = int(df["vehicle_id"].nunique())
    report["first_reading"] = str(df["measured_at"].min())
    report["last_reading"] = str(df["measured_at"].max())

    PROCESSED.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    df.to_csv(PROCESSED / "positions.csv.gz", index=False)
    (RESULTS / "data_quality.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                              encoding="utf-8")
    print(f"clean: {report['clean_readings']} readings kept from "
          f"{report['rows_in_snapshots']} rows in {len(files)} raw file(s)")


if __name__ == "__main__":
    main()
