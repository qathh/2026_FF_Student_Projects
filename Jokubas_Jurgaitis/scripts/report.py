"""Write the headline numbers into results/summary.md.

Input:  results/*.csv, results/*.json
Output: results/summary.md
"""

import json

import pandas as pd

from common import CONFIG, RESULTS


def pct(x):
    return f"{100 * x:.0f}%"


def main():
    quality = json.loads((RESULTS / "data_quality.json").read_text(encoding="utf-8"))
    overall = pd.read_csv(RESULTS / "punctuality_overall.csv").set_index("vehicle_type")
    routes = pd.read_csv(RESULTS / "punctuality_by_route.csv", dtype={"route": str})
    fit = json.loads((RESULTS / "fit.json").read_text(encoding="utf-8"))
    bunch = pd.read_csv(RESULTS / "bunching_by_route.csv", dtype={"route": str})
    ratio = pd.read_csv(RESULTS / "headway_ratio_histogram.csv")
    speed_hour = pd.read_csv(RESULTS / "speed_by_hour.csv")
    speed_route = pd.read_csv(RESULTS / "speed_by_route.csv", dtype={"route": str})

    lo, hi = CONFIG["on_time_window_seconds"]
    a = overall.loc["all"]
    bunched_share = ratio.loc[ratio["ratio_to"] <= CONFIG["bunched_below_ratio"], "readings"].sum() / ratio["readings"].sum()

    def name(row):
        return f"{'trolleybus' if row['vehicle_type'] == 'trolleybus' else 'bus'} {row['route']}"

    lines = [
        "# Summary",
        "",
        f"Data: {quality['clean_readings']:,} clean GPS readings of {quality['vehicles']} vehicles, "
        f"{quality['first_reading'][:16]} to {quality['last_reading'][:16]}.",
        "",
        "## Punctuality",
        "",
        f"- On time ({lo // 60:+d} to {hi // 60:+d} min): **{pct(a['on_time_share'])}** of readings; "
        f"late {pct(a['late_share'])}, early {pct(a['early_share'])}.",
        f"- Mean delay of a trip: {a['mean_delay_s']:.0f} ± {a['mean_delay_se_s']:.0f} s "
        f"(median of readings {a['median_delay_s']:.0f} s).",
    ]
    for vt in ["bus", "trolleybus"]:
        if vt in overall.index:
            lines.append(f"- {vt.capitalize()}es: {pct(overall.loc[vt, 'on_time_share'])} on time."
                         if vt == "bus" else
                         f"- Trolleybuses: {pct(overall.loc[vt, 'on_time_share'])} on time.")
    if len(routes):
        worst = routes.iloc[0]
        lines.append(f"- Least punctual route: {name(worst)}, {pct(worst['on_time_share'])} on time.")
    if "b_s_per_min" in fit:
        lines += ["", "## Delay along a trip", "",
                  f"- Straight-line fit: delay changes by {fit['b_s_per_min']:.2f} ± "
                  f"{fit['sigma_b_s_per_min']:.2f} s per minute of travel "
                  f"(χ²/ndf = {fit['chi2']:.1f}/{fit['ndf']})."]
    lines += ["", "## Bunching", "",
              f"- {pct(bunched_share)} of readings on frequent routes had less than half "
              f"the timetabled gap to the vehicle ahead."]
    if len(bunch):
        lines.append(f"- Most bunching: {name(bunch.iloc[0])} ({pct(bunch.iloc[0]['bunched_share'])} of readings).")
    lines += ["", "## Speed", ""]
    if len(speed_route):
        slow = speed_route.iloc[0]
        lines.append(f"- Slowest route: {name(slow)}, {slow['speed_kmh']:.1f} km/h including stops.")
    if len(speed_hour):
        h = speed_hour.loc[speed_hour["speed_kmh"].idxmin()]
        lines.append(f"- Slowest hour: {h['day_type']} {int(h['hour']):02d}:00, {h['speed_kmh']:.1f} km/h.")
    lines += ["", "Figures: `results/figures/`."]

    (RESULTS / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("report: results/summary.md")


if __name__ == "__main__":
    main()
