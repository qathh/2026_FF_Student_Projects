"""Draw the figures of the report from the tables in results/.

Input:  results/*.csv, results/fit.json, data/processed/shapes.csv
Output: results/figures/*.png
"""

import json

import matplotlib

matplotlib.use("Agg")  # draw to files, no window needed
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from common import CONFIG, PROCESSED, RESULTS

FIGURES = RESULTS / "figures"

# Colours: one fixed colour per thing, the same in every figure.
BLUE, ORANGE = "#257de0", "#f47230"
TYPE_COLOURS = {"bus": BLUE, "trolleybus": ORANGE}
DAY_COLOURS = {"weekday": BLUE, "weekend": ORANGE}
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e4e4e4"
# Speed map: one hue, darker = slower (the slow spots are what we look for).
SPEED_CMAP = LinearSegmentedColormap.from_list(
    "slow_dark", ["#0e3d7e", "#1b64be", "#338ced", "#84b9f3", "#cce3fd"])

plt.rcParams.update({
    "figure.dpi": 150, "savefig.bbox": "tight", "font.size": 10,
    "axes.edgecolor": GRID, "axes.labelcolor": TEXT, "axes.titlecolor": TEXT,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "xtick.color": TEXT_2, "ytick.color": TEXT_2, "legend.frameon": False,
})


def save(fig, name):
    fig.savefig(FIGURES / name)
    plt.close(fig)


def delay_histogram():
    h = pd.read_csv(RESULTS / "delay_histogram.csv")
    lo, hi = CONFIG["on_time_window_seconds"]
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.axvspan(lo / 60, hi / 60, color="#e8f2fc", zorder=0, label="on time")
    centres = (h["delay_from_s"] + h["delay_to_s"]) / 2 / 60
    ax.bar(centres, h["readings"] / h["readings"].sum() * 100, width=0.45, color=BLUE, zorder=2)
    ax.set(xlabel="Delay [min]  (negative = early; last bar = 15 min or more)",
           ylabel="Share of readings [%]", title="How late are vehicles?")
    ax.legend(loc="upper right")
    save(fig, "delay_histogram.png")


def by_hour(file, column, ylabel, title, name, percent=True):
    t = pd.read_csv(RESULTS / file)
    fig, ax = plt.subplots(figsize=(7, 3.5))
    for day_type, part in t.groupby("day_type"):
        y = part[column] * (100 if percent else 1)
        ax.plot(part["hour"], y, color=DAY_COLOURS[day_type], lw=2, marker="o", ms=4, label=day_type)
    ax.set(xlabel="Hour of day", ylabel=ylabel, title=title, xlim=(4, 24), xticks=range(4, 25, 2))
    ax.legend()
    save(fig, name)


def route_bars(file, column, xlabel, title, name, n=15, ascending=True, percent=True):
    t = pd.read_csv(RESULTS / file, dtype={"route": str})
    t = t.sort_values(column, ascending=ascending).head(n).iloc[::-1]
    labels = [f"{'T' if v == 'trolleybus' else 'Bus'} {r}" for v, r in zip(t["vehicle_type"], t["route"])]
    values = t[column] * (100 if percent else 1)
    fig, ax = plt.subplots(figsize=(7, 0.32 * len(t) + 1.2))
    ax.barh(labels, values, color=[TYPE_COLOURS[v] for v in t["vehicle_type"]], height=0.7)
    for y, v in enumerate(values):
        ax.text(v, y, f" {v:.0f}", va="center", color=TEXT_2, fontsize=8)
    ax.grid(axis="y", visible=False)
    ax.set(xlabel=xlabel, title=title)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in TYPE_COLOURS.values()]
    ax.legend(handles, ["bus", "trolleybus"], loc="upper left", bbox_to_anchor=(1.0, 1.0))
    save(fig, name)


def fit_plot():
    bins = pd.read_csv(RESULTS / "fit_bins.csv")
    fit = json.loads((RESULTS / "fit.json").read_text(encoding="utf-8"))
    if "b_s_per_min" not in fit:
        return
    fig, (ax, axp) = plt.subplots(2, 1, figsize=(7, 4.8), sharex=True,
                                  gridspec_kw={"height_ratios": [3, 1]})
    ax.errorbar(bins["minutes_since_start"], bins["mean_delay_s"], yerr=bins["se_s"],
                fmt="o", color=BLUE, ms=5, capsize=3, label="mean delay of trips ± standard error")
    x = np.linspace(0, CONFIG["fit_max_minutes"], 50)
    ax.plot(x, fit["a_s"] + fit["b_s_per_min"] * x, color=ORANGE, lw=2,
            label=f"fit: b = {fit['b_s_per_min']:.2f} ± {fit['sigma_b_s_per_min']:.2f} s/min,"
                  f"  χ²/ndf = {fit['chi2']:.1f}/{fit['ndf']}")
    ax.set(ylabel="Mean delay [s]", title="Does delay build up along a trip?")
    ax.legend(loc="upper left", fontsize=8)
    axp.bar(bins["minutes_since_start"], bins["pull"], width=2, color=BLUE)
    axp.axhline(0, color=TEXT_2, lw=1)
    axp.set(xlabel="Minutes since the trip started", ylabel="Pull")
    save(fig, "delay_fit.png")


def headway_histogram():
    h = pd.read_csv(RESULTS / "headway_ratio_histogram.csv")
    lo, hi = CONFIG["bunched_below_ratio"], CONFIG["big_gap_above_ratio"]
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.axvspan(0, lo, color="#fde3d6", zorder=0, label="bunched")
    ax.axvspan(hi, 3, color="#eeeeee", zorder=0, label="big gap")
    ax.bar(h["ratio_from"] + 0.05, h["readings"] / h["readings"].sum() * 100, width=0.08, color=BLUE, zorder=2)
    ax.set(xlabel="Actual gap to the vehicle ahead ÷ timetabled gap  (1 = exactly as planned)",
           ylabel="Share of readings [%]", title="Do vehicles keep their spacing?", xlim=(0, 3))
    ax.legend(loc="upper right")
    save(fig, "headway_ratio.png")


def speed_map():
    grid = pd.read_csv(RESULTS / "speed_grid.csv")
    shapes = pd.read_csv(PROCESSED / "shapes.csv")
    fig, ax = plt.subplots(figsize=(7, 6.5))
    for _, s in shapes.groupby("shape_id"):
        ax.plot(s["shape_pt_lon"], s["shape_pt_lat"], color="#d6d6d6", lw=0.6, zorder=1)
    vmax = np.nanpercentile(grid["speed_kmh"], 95) if len(grid) else 40
    sc = ax.scatter(grid["cell_lon"], grid["cell_lat"], c=grid["speed_kmh"], cmap=SPEED_CMAP,
                    vmin=0, vmax=vmax, s=14, marker="s", zorder=2)
    ax.set_aspect(1 / np.cos(np.radians(54.69)))
    ax.set(xlim=(25.12, 25.42), ylim=(54.62, 54.78), xticks=[], yticks=[],
           title="Where are vehicles slow?  (darker = slower)")
    ax.grid(False)
    for side in ax.spines.values():
        side.set_visible(False)
    bar = fig.colorbar(sc, ax=ax, shrink=0.6, pad=0.01)
    bar.set_label("Average speed incl. stops [km/h]", color=TEXT)
    save(fig, "speed_map.png")


def main():
    FIGURES.mkdir(parents=True, exist_ok=True)
    delay_histogram()
    by_hour("punctuality_by_hour.csv", "on_time_share", "On time [%]",
            "On-time share by hour", "on_time_by_hour.png")
    route_bars("punctuality_by_route.csv", "on_time_share", "On time [%]",
               "Least punctual routes", "least_punctual_routes.png")
    fit_plot()
    headway_histogram()
    route_bars("bunching_by_route.csv", "bunched_share", "Readings bunched [%]",
               "Routes that bunch most", "most_bunched_routes.png", ascending=False)
    by_hour("speed_by_hour.csv", "speed_kmh", "Average speed [km/h]",
            "Average speed by hour", "speed_by_hour.png", percent=False)
    route_bars("speed_by_route.csv", "speed_kmh", "Average speed incl. stops [km/h]",
               "Slowest routes", "slowest_routes.png", percent=False)
    speed_map()
    print(f"plot: {len(list(FIGURES.glob('*.png')))} figures in {FIGURES.relative_to(RESULTS.parent)}")


if __name__ == "__main__":
    main()
