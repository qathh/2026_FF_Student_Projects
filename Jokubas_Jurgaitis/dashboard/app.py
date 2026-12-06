"""Vilnius public transport dashboard.

Run from the Jokubas_Jurgaitis folder:
    streamlit run dashboard/app.py

Tab "Live now" downloads the live feed every 30 s.
The other tabs show the analysis of the collected days, read from results/
(rebuild them with `bash rebuild.sh`).
"""

import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from clean import parse_feed  # noqa: E402
from common import CONFIG, PROCESSED, RESULTS  # noqa: E402

BLUE, ORANGE, GREY, RED = "#257de0", "#f47230", "#9c9c9c", "#d03b3b"
TYPE_COLOURS = {"bus": BLUE, "trolleybus": ORANGE}
DAY_COLOURS = {"weekday": BLUE, "weekend": ORANGE}
STATUS_ORDER = ["early", "on time", "late", "very late (> 10 min)", "no timetable data"]
STATUS_COLOURS = {"early": BLUE, "on time": "#2e9e58", "late": ORANGE,
                  "very late (> 10 min)": RED, "no timetable data": GREY}
VILNIUS = {"lat": 54.69, "lon": 25.28}
LO, HI = CONFIG["on_time_window_seconds"]

st.set_page_config(page_title="Vilnius public transport", page_icon="🚌", layout="wide")


def style(fig, height=360):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10),
                      legend=dict(orientation="h", y=1.08, x=0), font=dict(size=13))
    return fig


@st.cache_data
def table(name):
    path = RESULTS / name
    return pd.read_csv(path, dtype={"route": str}) if path.exists() else None


def route_label(df):
    return df["vehicle_type"].map({"bus": "Bus ", "trolleybus": "Trolleybus "}) + df["route"]


# -------------------------------------------------------------------- live
@st.cache_data(ttl=25, show_spinner=False)
def live_feed():
    request = urllib.request.Request(CONFIG["gps_url"], headers={"User-Agent": "student-project/1.0"})
    with urllib.request.urlopen(request, timeout=20) as response:
        text = response.read().decode("utf-8", errors="replace")
    fetched = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return parse_feed(text, fetched)


def status(row):
    if pd.isna(row["delay_s"]) or not row["in_service"]:
        return "no timetable data"
    if row["delay_s"] < LO:
        return "early"
    if row["delay_s"] <= HI:
        return "on time"
    return "late" if row["delay_s"] <= 600 else "very late (> 10 min)"


@st.fragment(run_every=30)
def live_tab():
    try:
        df = live_feed()
    except Exception as error:
        st.error(f"Could not download the live feed: {error}")
        return
    df["status"] = df.apply(status, axis=1)
    df["delay_min"] = (df["delay_s"] / 60).round(1)
    service = df[df["in_service"] & df["delay_s"].notna()]

    c = st.columns(4)
    c[0].metric("Vehicles on the road", len(df))
    c[1].metric("On a timetabled trip", len(service))
    c[2].metric("On time now", f"{service['on_time'].mean():.0%}" if len(service) else "–")
    c[3].metric("Median delay now", f"{service['delay_s'].median():.0f} s" if len(service) else "–")

    left, right = st.columns([3, 2])
    with left:
        fig = px.scatter_map(
            df, lat="lat", lon="lon", color="status", category_orders={"status": STATUS_ORDER},
            color_discrete_map=STATUS_COLOURS, hover_name=route_label(df),
            hover_data={"delay_min": True, "speed_kmh": True, "direction_name": True,
                        "lat": False, "lon": False, "status": False},
            labels={"delay_min": "delay [min]", "speed_kmh": "speed [km/h]", "direction_name": "towards"},
            center=VILNIUS, zoom=10.8, map_style="carto-positron")
        fig.update_traces(marker=dict(size=9))
        st.plotly_chart(style(fig, 560), use_container_width=True)
    with right:
        st.markdown("**Most delayed right now**")
        worst = service.sort_values("delay_s", ascending=False).head(12)
        st.dataframe(pd.DataFrame({"route": route_label(worst), "towards": worst["direction_name"],
                                   "delay [min]": worst["delay_min"]}),
                     hide_index=True, use_container_width=True)
        counts = df["status"].value_counts().reindex(STATUS_ORDER).fillna(0)
        fig = go.Figure(go.Bar(x=counts.values, y=counts.index, orientation="h",
                               marker_color=[STATUS_COLOURS[s] for s in counts.index]))
        fig.update_yaxes(autorange="reversed")
        st.plotly_chart(style(fig, 230), use_container_width=True)
    st.caption(f"Updated {df['fetched_at'].max():%H:%M:%S} · refreshes every 30 s · "
               f"on time = {LO // 60:+d} to {HI // 60:+d} min · source: stops.lt")


# --------------------------------------------------------------- analysis
def punctuality_tab():
    overall = table("punctuality_overall.csv").set_index("vehicle_type")
    a = overall.loc["all"]
    c = st.columns(4)
    c[0].metric("On time", f"{a['on_time_share']:.0%}")
    c[1].metric("Late (> 3 min)", f"{a['late_share']:.0%}")
    c[2].metric("Early (> 1 min)", f"{a['early_share']:.0%}")
    c[3].metric("Mean delay of a trip", f"{a['mean_delay_s']:.0f} ± {a['mean_delay_se_s']:.0f} s")

    left, right = st.columns(2)
    with left:
        h = table("punctuality_by_hour.csv").assign(on_time=lambda d: d["on_time_share"] * 100)
        fig = px.line(h, x="hour", y="on_time", color="day_type", markers=True,
                      color_discrete_map=DAY_COLOURS, title="On time by hour of day",
                      labels={"on_time": "on time [%]", "hour": "hour", "day_type": ""})
        st.plotly_chart(style(fig), use_container_width=True)
    with right:
        hist = table("delay_histogram.csv")
        hist["delay_min"] = (hist["delay_from_s"] + 15) / 60
        hist["share"] = hist["readings"] / hist["readings"].sum() * 100
        fig = px.bar(hist, x="delay_min", y="share", title="Distribution of delays",
                     labels={"delay_min": "delay [min] (last bar: 15 min or more)", "share": "readings [%]"},
                     color_discrete_sequence=[BLUE])
        fig.add_vrect(x0=LO / 60, x1=HI / 60, fillcolor="#e8f2fc", line_width=0, layer="below")
        st.plotly_chart(style(fig), use_container_width=True)

    left, right = st.columns(2)
    with left:
        bins = table("fit_bins.csv")
        fit = json.loads((RESULTS / "fit.json").read_text(encoding="utf-8"))
        fig = go.Figure(go.Scatter(x=bins["minutes_since_start"], y=bins["mean_delay_s"], mode="markers",
                                   error_y=dict(array=bins["se_s"]), marker=dict(color=BLUE, size=9),
                                   name="mean delay of trips ± SE"))
        if "b_s_per_min" in fit:
            x = [0, CONFIG["fit_max_minutes"]]
            fig.add_scatter(x=x, y=[fit["a_s"] + fit["b_s_per_min"] * v for v in x], mode="lines",
                            line=dict(color=ORANGE, width=3),
                            name=f"fit: {fit['b_s_per_min']:.2f} ± {fit['sigma_b_s_per_min']:.2f} s/min, "
                                 f"χ²/ndf = {fit['chi2']:.0f}/{fit['ndf']}")
        fig.update_layout(title="Does delay build up along a trip?",
                          xaxis_title="minutes since the trip started", yaxis_title="mean delay [s]")
        st.plotly_chart(style(fig), use_container_width=True)
    with right:
        r = table("punctuality_by_route.csv")
        st.markdown("**Routes** (click a column to sort)")
        st.dataframe(pd.DataFrame({
            "route": route_label(r), "on time [%]": (r["on_time_share"] * 100).round(0),
            "late [%]": (r["late_share"] * 100).round(0), "median delay [s]": r["median_delay_s"],
            "trips": r["trips"]}), hide_index=True, use_container_width=True, height=330)


def bunching_tab():
    st.caption("Compares each vehicle's gap to the one ahead with the gap in the timetable. "
               f"Bunched: less than {CONFIG['bunched_below_ratio']} of the planned gap; "
               f"big gap: more than {CONFIG['big_gap_above_ratio']}. Routes running at least every "
               f"{CONFIG['frequent_route_max_headway_s'] // 60} min.")
    left, right = st.columns(2)
    with left:
        h = table("headway_ratio_histogram.csv")
        h["share"] = h["readings"] / h["readings"].sum() * 100
        fig = px.bar(h, x=h["ratio_from"] + 0.05, y="share", color_discrete_sequence=[BLUE],
                     title="Actual gap ÷ planned gap (1 = as planned)",
                     labels={"x": "gap ratio", "share": "readings [%]"})
        fig.add_vrect(x0=0, x1=CONFIG["bunched_below_ratio"], fillcolor="#fde3d6", line_width=0, layer="below")
        fig.add_vrect(x0=CONFIG["big_gap_above_ratio"], x1=3, fillcolor="#eeeeee", line_width=0, layer="below")
        st.plotly_chart(style(fig), use_container_width=True)
    with right:
        h = table("bunching_by_hour.csv").assign(bunched=lambda d: d["bunched_share"] * 100)
        fig = px.line(h, x="hour", y="bunched", color="day_type", markers=True,
                      color_discrete_map=DAY_COLOURS, title="Bunched readings by hour",
                      labels={"bunched": "bunched [%]", "day_type": ""})
        st.plotly_chart(style(fig), use_container_width=True)
    r = table("bunching_by_route.csv")
    st.dataframe(pd.DataFrame({
        "route": route_label(r), "planned gap [min]": r["scheduled_headway_min"].round(0),
        "bunched [%]": (r["bunched_share"] * 100).round(1), "big gap [%]": (r["big_gap_share"] * 100).round(1),
        "irregularity (CV)": r["ratio_cv"].round(2), "trips": r["trips"]}),
        hide_index=True, use_container_width=True)


def speed_tab():
    st.caption("Speed between two GPS readings of the same vehicle, so time at stops and traffic "
               "lights counts: the speed a passenger experiences. Areas around end stations are left out.")
    grid = table("speed_grid.csv")
    left, right = st.columns([3, 2])
    with left:
        fig = px.scatter_map(grid, lat="cell_lat", lon="cell_lon", color="speed_kmh",
                             color_continuous_scale=["#0e3d7e", "#1b64be", "#338ced", "#84b9f3", "#cce3fd"],
                             range_color=(0, grid["speed_kmh"].quantile(0.95) if len(grid) else 40),
                             hover_data={"speed_kmh": ":.1f", "segments": True,
                                         "cell_lat": False, "cell_lon": False},
                             labels={"speed_kmh": "km/h"}, center=VILNIUS, zoom=10.8,
                             map_style="carto-positron", title="Average speed (darker = slower)")
        fig.update_traces(marker=dict(size=10, opacity=0.85))
        st.plotly_chart(style(fig, 560), use_container_width=True)
    with right:
        h = table("speed_by_hour.csv")
        fig = px.line(h, x="hour", y="speed_kmh", color="day_type", markers=True,
                      color_discrete_map=DAY_COLOURS, title="Average speed by hour",
                      labels={"speed_kmh": "km/h", "day_type": ""})
        st.plotly_chart(style(fig, 260), use_container_width=True)
        r = table("speed_by_route.csv")
        st.dataframe(pd.DataFrame({"route": route_label(r), "speed [km/h]": r["speed_kmh"].round(1),
                                   "segments": r["segments"]}),
                     hide_index=True, use_container_width=True, height=260)


def about_tab():
    q = json.loads((RESULTS / "data_quality.json").read_text(encoding="utf-8"))
    st.markdown(f"""
**Data collected:** {q['first_reading'][:16]} to {q['last_reading'][:16]},
{q['clean_readings']:,} clean GPS readings of {q['vehicles']} vehicles.

**Sources:** live vehicle positions (`gps_full.txt`) and the GTFS timetable from
[stops.lt](https://www.stops.lt/vilnius/), saved every minute by `scripts/collect.py`.

**Data quality:** rows removed by each check in `scripts/clean.py`:""")
    st.json(q["removed"])
    st.markdown(f"Delays over an hour were treated as missing: {q['delays_blanked_over_1h']} readings.")


st.title("🚌 Vilnius public transport")
if not (RESULTS / "punctuality_overall.csv").exists() or not (PROCESSED / "positions.csv.gz").exists():
    st.warning("No analysis results yet: run `bash rebuild.sh` first. The live tab works anyway.")
    live_tab()
else:
    tabs = st.tabs(["🔴 Live now", "⏱️ Punctuality", "🚌🚌 Bunching", "🐢 Speed", "ℹ️ About the data"])
    with tabs[0]:
        live_tab()
    with tabs[1]:
        punctuality_tab()
    with tabs[2]:
        bunching_tab()
    with tabs[3]:
        speed_tab()
    with tabs[4]:
        about_tab()
