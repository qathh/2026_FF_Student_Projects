"""Statistics for the three questions of the project.

Input:  data/processed/positions.csv.gz, data/processed/scheduled_trips.csv
Output (all in results/):
    punctuality_overall.csv, punctuality_by_route.csv, punctuality_by_hour.csv,
    delay_histogram.csv                          -> are vehicles on time?
    fit_bins.csv, fit.json                       -> does delay build up along a trip?
    bunching_by_route.csv, bunching_by_hour.csv,
    headway_ratio_histogram.csv                  -> do vehicles arrive in pairs?
    speed_by_route.csv, speed_by_hour.csv,
    speed_grid.csv                               -> where and when are they slow?

Uncertainties: readings of the same trip are not independent (a late bus stays
late), so means are taken over trips, not readings: first the mean of each
trip, then the mean of those, with standard error = std / sqrt(number of trips).
"""

import json

import numpy as np
import pandas as pd

from common import CONFIG, PROCESSED, RESULTS

ON_TIME_LO, ON_TIME_HI = CONFIG["on_time_window_seconds"]


def load():
    pos = pd.read_csv(PROCESSED / "positions.csv.gz", parse_dates=["measured_at"],
                      dtype={"route": str, "gtfs_trip_id": str})
    sched = pd.read_csv(PROCESSED / "scheduled_trips.csv", dtype={"route": str})
    sched = sched[["date", "gtfs_trip_id", "route_id", "direction_id", "scheduled_headway_s"]]
    pos = pos.merge(sched, on=["date", "gtfs_trip_id"], how="left")
    pos["measured_at"] = pd.to_datetime(pos["measured_at"], utc=True).dt.tz_convert("Europe/Vilnius")
    pos["day_type"] = np.where(pos["weekday"], "weekday", "weekend")
    pos["trip_key"] = pos["date"] + "/" + pos["trip_id"].astype(str)
    return pos


def trip_mean_stats(df, value, by):
    """Mean of per-trip means, its standard error, and the number of trips, per group."""
    per_trip = df.groupby(by + ["trip_key"])[value].mean().reset_index()
    g = per_trip.groupby(by)[value]
    out = pd.DataFrame({"trips": g.size(), "mean": g.mean(), "std": g.std()})
    out["se"] = out["std"] / np.sqrt(out["trips"])
    return out.drop(columns="std")


# ---------------------------------------------------------------- punctuality
def punctuality(pos):
    p = pos[pos["in_service"] & pos["delay_s"].notna()].copy()
    p["late"] = p["delay_s"] > ON_TIME_HI
    p["early"] = p["delay_s"] < ON_TIME_LO

    def table(df, by):
        g = df.groupby(by)
        shares = pd.DataFrame({
            "readings": g.size(),
            "on_time_share": g["on_time"].mean(),
            "late_share": g["late"].mean(),
            "early_share": g["early"].mean(),
            "median_delay_s": g["delay_s"].median(),
        })
        stats = trip_mean_stats(df, "delay_s", by).rename(
            columns={"mean": "mean_delay_s", "se": "mean_delay_se_s"})
        return shares.join(stats).reset_index()

    # one row per vehicle type, plus one row for all vehicles together
    overall = pd.concat([table(p, ["vehicle_type"]),
                         table(p.assign(vehicle_type="all"), ["vehicle_type"])], ignore_index=True)

    by_route = table(p, ["vehicle_type", "route"])
    by_route = by_route[by_route["trips"] >= CONFIG["min_trips_per_route"]]
    by_route = by_route.sort_values("on_time_share")

    by_hour = table(p, ["day_type", "hour"])

    edges = np.arange(-300, 901, 30)
    counts, _ = np.histogram(p["delay_s"].clip(edges[0], edges[-1] - 1), bins=edges)
    hist = pd.DataFrame({"delay_from_s": edges[:-1], "delay_to_s": edges[1:], "readings": counts})

    overall.to_csv(RESULTS / "punctuality_overall.csv", index=False)
    by_route.to_csv(RESULTS / "punctuality_by_route.csv", index=False)
    by_hour.to_csv(RESULTS / "punctuality_by_hour.csv", index=False)
    hist.to_csv(RESULTS / "delay_histogram.csv", index=False)
    return p


# ------------------------------------------------------------------- the fit
def weighted_line_fit(x, y, sigma):
    """Least-squares straight line y = a + b*x with uncertainties sigma on y.

    Minimises chi2 = sum(((y - a - b*x) / sigma)**2). The solution and the
    covariance of (a, b) come from the normal equations, as in Lecture 9.
    """
    w = 1 / sigma**2
    design = np.column_stack([np.ones_like(x), x])
    cov = np.linalg.inv(design.T @ (design * w[:, None]))
    a, b = cov @ design.T @ (w * y)
    model = a + b * x
    pulls = (y - model) / sigma
    return {"a": a, "b": b, "sigma_a": np.sqrt(cov[0, 0]), "sigma_b": np.sqrt(cov[1, 1]),
            "chi2": float(np.sum(pulls**2)), "ndf": len(x) - 2, "model": model, "pulls": pulls}


def delay_build_up(p):
    """Does a vehicle fall further behind the longer its trip has been running?"""
    minutes_of_day = p["measured_at"].dt.hour * 60 + p["measured_at"].dt.minute + p["measured_at"].dt.second / 60
    since_start = minutes_of_day - p["trip_start_min"]
    since_start = since_start.where(since_start > -60, since_start + 1440)  # trips across midnight
    step, top = CONFIG["fit_bin_minutes"], CONFIG["fit_max_minutes"]
    d = p.assign(minutes=since_start)
    d = d[(d["minutes"] >= 0) & (d["minutes"] < top)]
    d["bin"] = (d["minutes"] // step) * step + step / 2

    bins = trip_mean_stats(d, "delay_s", ["bin"]).reset_index()
    bins = bins[(bins["trips"] >= CONFIG["fit_min_trips_per_bin"]) & (bins["se"] > 0)]
    bins = bins.rename(columns={"bin": "minutes_since_start", "mean": "mean_delay_s", "se": "se_s"})

    result = {"description": "mean delay [s] = a + b * minutes since the trip started",
              "bins_used": len(bins)}
    if len(bins) >= 3:
        fit = weighted_line_fit(bins["minutes_since_start"].to_numpy(),
                                bins["mean_delay_s"].to_numpy(), bins["se_s"].to_numpy())
        bins["fit_s"] = fit["model"]
        bins["pull"] = fit["pulls"]
        result.update({
            "a_s": round(fit["a"], 2), "sigma_a_s": round(fit["sigma_a"], 2),
            "b_s_per_min": round(fit["b"], 3), "sigma_b_s_per_min": round(fit["sigma_b"], 3),
            "chi2": round(fit["chi2"], 2), "ndf": fit["ndf"],
            "chi2_per_ndf": round(fit["chi2"] / fit["ndf"], 2) if fit["ndf"] > 0 else None,
        })
    else:
        result["note"] = "not enough data for a fit yet"
    bins.to_csv(RESULTS / "fit_bins.csv", index=False)
    (RESULTS / "fit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


# ------------------------------------------------------------------ bunching
def bunching(pos):
    """Gap to the vehicle ahead, compared with the gap the timetable plans."""
    b = pos[pos["in_service"] & (pos["gap_ahead_s"] > 0)
            & pos["scheduled_headway_s"].between(120, CONFIG["frequent_route_max_headway_s"])].copy()
    b["ratio"] = b["gap_ahead_s"] / b["scheduled_headway_s"]
    b["bunched"] = b["ratio"] < CONFIG["bunched_below_ratio"]
    b["big_gap"] = b["ratio"] > CONFIG["big_gap_above_ratio"]

    def table(by):
        g = b.groupby(by)
        return pd.DataFrame({
            "readings": g.size(),
            "trips": g["trip_key"].nunique(),
            "scheduled_headway_min": g["scheduled_headway_s"].median() / 60,
            "bunched_share": g["bunched"].mean(),
            "big_gap_share": g["big_gap"].mean(),
            "ratio_median": g["ratio"].median(),
            # how irregular the gaps are: 0 = perfectly even
            "ratio_cv": g["ratio"].std() / g["ratio"].mean(),
        }).reset_index()

    by_route = table(["vehicle_type", "route"])
    by_route = by_route[by_route["readings"] >= CONFIG["min_readings_per_route"]]
    by_route.sort_values("bunched_share", ascending=False).to_csv(RESULTS / "bunching_by_route.csv", index=False)
    table(["day_type", "hour"]).to_csv(RESULTS / "bunching_by_hour.csv", index=False)

    edges = np.arange(0, 3.01, 0.1)
    counts, _ = np.histogram(b["ratio"].clip(0, 2.999), bins=edges)
    pd.DataFrame({"ratio_from": edges[:-1].round(1), "ratio_to": edges[1:].round(1),
                  "readings": counts}).to_csv(RESULTS / "headway_ratio_histogram.csv", index=False)
    return b


# --------------------------------------------------------------------- speed
def haversine_m(lat1, lon1, lat2, lon2):
    r = 6_371_000
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi, dlmb = p2 - p1, np.radians(lon2 - lon1)
    h = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlmb / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(h))


def segments(pos):
    """Pieces of travel between two readings of the same vehicle on the same trip.

    Speed = distance / time between the readings, so time standing at stops
    and at traffic lights counts too: the speed a passenger experiences.
    """
    s = pos[pos["in_service"]].sort_values(["vehicle_id", "measured_at"])
    nxt = s.groupby("vehicle_id").shift(-1)
    dt = (nxt["measured_at"] - s["measured_at"]).dt.total_seconds()
    seg = pd.DataFrame({
        "vehicle_type": s["vehicle_type"], "route": s["route"], "day_type": s["day_type"],
        "hour": s["hour"], "dt_s": dt,
        "dist_m": haversine_m(s["lat"], s["lon"], nxt["lat"], nxt["lon"]),
        "lat": (s["lat"] + nxt["lat"]) / 2, "lon": (s["lon"] + nxt["lon"]) / 2,
        "same_trip": s["trip_id"] == nxt["trip_id"],
    })
    lo, hi = CONFIG["segment_seconds"]
    seg = seg[seg["same_trip"] & seg["dt_s"].between(lo, hi)]
    seg["speed_kmh"] = seg["dist_m"] / seg["dt_s"] * 3.6
    return seg[seg["speed_kmh"] <= CONFIG["max_segment_speed_kmh"]]


def near_terminal(seg, radius_m):
    """True for segments within radius_m of a terminal stop."""
    term = pd.read_csv(PROCESSED / "terminals.csv")
    near = np.zeros(len(seg), dtype=bool)
    lat, lon = seg["lat"].to_numpy(), seg["lon"].to_numpy()
    for t_lat, t_lon in zip(term["stop_lat"], term["stop_lon"]):
        near |= haversine_m(lat, lon, t_lat, t_lon) < radius_m
    return near


def speed(pos):
    seg = segments(pos)
    seg = seg[~near_terminal(seg, CONFIG["terminal_radius_m"])]

    def table(df, by):
        g = df.groupby(by)
        # total distance / total time: long segments count more, as they should
        return pd.DataFrame({
            "segments": g.size(),
            "speed_kmh": g["dist_m"].sum() / g["dt_s"].sum() * 3.6,
        }).reset_index()

    by_route = table(seg, ["vehicle_type", "route"])
    by_route = by_route[by_route["segments"] >= CONFIG["min_readings_per_route"]]
    by_route.sort_values("speed_kmh").to_csv(RESULTS / "speed_by_route.csv", index=False)
    table(seg, ["day_type", "hour"]).to_csv(RESULTS / "speed_by_hour.csv", index=False)

    # Square grid cells of about grid_cell_m metres.
    cell = CONFIG["grid_cell_m"]
    dlat = cell / 111_320
    dlon = cell / (111_320 * np.cos(np.radians(54.69)))
    seg = seg.assign(cell_lat=(np.floor(seg["lat"] / dlat) + 0.5) * dlat,
                     cell_lon=(np.floor(seg["lon"] / dlon) + 0.5) * dlon)
    grid = table(seg, ["cell_lat", "cell_lon"])
    grid = grid[grid["segments"] >= CONFIG["min_segments_per_cell"]]
    grid.round({"cell_lat": 6, "cell_lon": 6, "speed_kmh": 2}).to_csv(RESULTS / "speed_grid.csv", index=False)
    return seg


def main():
    RESULTS.mkdir(parents=True, exist_ok=True)
    pos = load()
    p = punctuality(pos)
    fit = delay_build_up(p)
    b = bunching(pos)
    seg = speed(pos)
    print(f"analyse: {len(p)} delay readings, {len(b)} gap readings, {len(seg)} speed segments; "
          f"fit slope {fit.get('b_s_per_min', 'n/a')} s/min")


if __name__ == "__main__":
    main()
