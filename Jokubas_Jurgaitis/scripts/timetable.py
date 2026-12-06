"""Extract what the analysis needs from the GTFS timetable.

Input:  data/raw/gtfs/gtfs_*.zip (newest)
Output: data/processed/scheduled_trips.csv  one row per trip on each collected day:
            date, gtfs_trip_id, route, direction_id, start_s, scheduled_headway_s
        data/processed/shapes.csv           route lines, for drawing maps
        data/processed/terminals.csv        first and last stops of all trips

The scheduled headway of a trip is the time between its start and the start of
the previous trip of the same route in the same direction on the same day:
how far behind the bus ahead it is meant to run.
"""

import json
import zipfile

import pandas as pd

from common import PROCESSED, RESULTS, latest_gtfs


def read(zf, name, **kwargs):
    return pd.read_csv(zf.open(name), encoding="utf-8-sig", **kwargs)


def to_seconds(hhmmss):
    """'25:10:00' -> 90600. GTFS times can pass 24:00 for trips after midnight."""
    h, m, s = hhmmss.str.split(":", expand=True).astype(int).T.values
    return h * 3600 + m * 60 + s


def active_services(calendar, calendar_dates, date):
    """service_ids that run on the given date (a pandas Timestamp)."""
    day_name = date.day_name().lower()
    ymd = int(date.strftime("%Y%m%d"))
    regular = calendar[(calendar["start_date"] <= ymd) & (calendar["end_date"] >= ymd)
                       & (calendar[day_name] == 1)]["service_id"]
    exceptions = calendar_dates[calendar_dates["date"] == ymd]
    added = exceptions[exceptions["exception_type"] == 1]["service_id"]
    removed = exceptions[exceptions["exception_type"] == 2]["service_id"]
    return (set(regular) | set(added)) - set(removed)


def main():
    path = latest_gtfs()
    positions_dates = json.loads((RESULTS / "data_quality.json").read_text(encoding="utf-8"))
    first = pd.Timestamp(positions_dates["first_reading"]).date()
    last = pd.Timestamp(positions_dates["last_reading"]).date()
    dates = pd.date_range(first, last, freq="D")

    with zipfile.ZipFile(path) as zf:
        routes = read(zf, "routes.txt", dtype=str)[["route_id", "route_short_name"]]
        trips = read(zf, "trips.txt", dtype={"service_id": str})[
            ["route_id", "service_id", "trip_id", "direction_id", "shape_id"]]
        calendar = read(zf, "calendar.txt", dtype={"service_id": str})
        calendar_dates = read(zf, "calendar_dates.txt", dtype={"service_id": str})
        stop_times = read(zf, "stop_times.txt", usecols=["trip_id", "departure_time", "stop_sequence", "stop_id"],
                          dtype={"stop_id": str})
        stops = read(zf, "stops.txt", dtype={"stop_id": str})[["stop_id", "stop_lat", "stop_lon"]]
        shapes = read(zf, "shapes.txt")

    # Start of each trip = departure from its first stop.
    first_stop = stop_times.sort_values("stop_sequence").drop_duplicates("trip_id")
    starts = first_stop.assign(start_s=to_seconds(first_stop["departure_time"]))[["trip_id", "start_s"]]
    trips = trips.merge(starts, on="trip_id").merge(routes, on="route_id")

    per_day = []
    for date in dates:
        day = trips[trips["service_id"].isin(active_services(calendar, calendar_dates, date))].copy()
        # route_id, not the route number: bus 1 and trolleybus 1 are different routes.
        day = day.sort_values(["route_id", "direction_id", "start_s"])
        day["scheduled_headway_s"] = day.groupby(["route_id", "direction_id"])["start_s"].diff()
        day["date"] = date.strftime("%Y-%m-%d")
        per_day.append(day)

    out = pd.concat(per_day, ignore_index=True).rename(
        columns={"trip_id": "gtfs_trip_id", "route_short_name": "route"})
    out = out[["date", "gtfs_trip_id", "route_id", "route", "direction_id", "start_s", "scheduled_headway_s", "shape_id"]]

    PROCESSED.mkdir(parents=True, exist_ok=True)
    out.to_csv(PROCESSED / "scheduled_trips.csv", index=False)

    # Terminal stops (first and last stop of any trip): vehicles stand there between
    # trips, which would look like a traffic jam on the speed map.
    order = stop_times.sort_values("stop_sequence")
    ends = pd.concat([order.drop_duplicates("trip_id", keep="first"),
                      order.drop_duplicates("trip_id", keep="last")])
    terminals = stops[stops["stop_id"].isin(ends["stop_id"])]
    terminals.to_csv(PROCESSED / "terminals.csv", index=False)

    # Route lines: keep every 3rd point, enough for a city-scale map.
    shapes = shapes.sort_values(["shape_id", "shape_pt_sequence"])
    shapes = shapes[shapes.groupby("shape_id").cumcount() % 3 == 0]
    shapes[["shape_id", "shape_pt_lat", "shape_pt_lon"]].to_csv(PROCESSED / "shapes.csv", index=False)

    print(f"timetable: {len(out)} scheduled trips on {len(dates)} day(s) from {path.name}")


if __name__ == "__main__":
    main()
