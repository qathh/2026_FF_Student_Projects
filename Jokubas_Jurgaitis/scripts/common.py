"""Paths and settings shared by all scripts."""

import json
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG = json.loads((PROJECT_DIR / "config.json").read_text(encoding="utf-8"))

RAW_GPS = PROJECT_DIR / "data" / "raw" / "gps"
RAW_GTFS = PROJECT_DIR / "data" / "raw" / "gtfs"
PROCESSED = PROJECT_DIR / "data" / "processed"
RESULTS = PROJECT_DIR / "results"

TIMEZONE = "Europe/Vilnius"

# English names for the columns of the live feed (gps_full.txt).
GPS_COLUMNS = {
    "Transportas": "vehicle_type",
    "Marsrutas": "route",
    "ReisoID": "trip_id",
    "MasinosNumeris": "vehicle_id",
    "Ilguma": "lon",
    "Platuma": "lat",
    "Greitis": "speed_kmh",
    "Azimutas": "heading_deg",
    "ReisoPradziaMinutemis": "trip_start_min",
    "NuokrypisSekundemis": "delay_s",
    "MatavimoLaikas": "measured_s",
    "MasinosTipas": "model",
    "KryptiesTipas": "direction_type",
    "KryptiesPavadinimas": "direction_name",
    "ReisoIdGTFS": "gtfs_trip_id",
    "IntervalasPries": "gap_ahead_s",
    "IntervalasPaskui": "gap_behind_s",
}

VEHICLE_TYPES = {"Autobusai": "bus", "Troleibusai": "trolleybus"}


def latest_gtfs():
    """Path of the newest saved GTFS timetable."""
    files = sorted(RAW_GTFS.glob("gtfs_*.zip"))
    if not files:
        raise FileNotFoundError(f"No GTFS file in {RAW_GTFS}. Run scripts/collect.py first.")
    return files[-1]
