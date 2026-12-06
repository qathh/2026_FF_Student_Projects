"""Checks of the scripts on small hand-made inputs, where the answer is known."""

import gzip
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import analyse  # noqa: E402
import clean  # noqa: E402

HEADER = ("Transportas,Marsrutas,ReisoID,MasinosNumeris,Ilguma,Platuma,Greitis,Azimutas,"
          "ReisoPradziaMinutemis,NuokrypisSekundemis,MatavimoLaikas,MasinosTipas,KryptiesTipas,"
          "KryptiesPavadinimas,ReisoIdGTFS,IntervalasPries,IntervalasPaskui,")
# A trolleybus on route 2 at 20:11:36 local time (72696 s after midnight), 112 s late.
ROW = "Troleibusai,2,27271091957,1698,25310480,54704847,22,194,1197,112,72696,KZ,A>B,Stotis,T2-07-6-260907-ab-2000,668,410,"


def test_parse_feed_units_and_time():
    df = clean.parse_feed(HEADER + "\n" + ROW, "2026-12-06T18:11:40+00:00")
    r = df.iloc[0]
    assert r["vehicle_type"] == "trolleybus"
    assert abs(r["lat"] - 54.704847) < 1e-9 and abs(r["lon"] - 25.310480) < 1e-9
    assert str(r["measured_at"]) == "2026-12-06 20:11:36+02:00"
    assert r["delay_s"] == 112 and r["on_time"]          # 112 s is inside -60..180 s
    assert r["in_service"]                               # trip started at 19:57 (1197 min)


def test_reading_before_midnight_downloaded_after(tmp_path):
    # Measured at 23:59:50, downloaded at 00:00:20 local: belongs to the day before.
    row = ROW.replace(",72696,", ",86390,")
    df = clean.parse_feed(HEADER + "\n" + row, "2026-12-06T22:00:20+00:00")
    assert str(df.iloc[0]["measured_at"]) == "2026-12-06 23:59:50+02:00"


def test_read_raw_file_two_snapshots(tmp_path):
    path = tmp_path / "gps_2026-12-06.txt.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for t in ["2026-12-06T18:11:31+00:00", "2026-12-06T18:12:31+00:00"]:
            f.write(f"#FETCHED_AT_UTC={t}\n{HEADER}\n{ROW}\n")
    raw = clean.read_raw_file(path)
    assert len(raw) == 2
    assert list(raw["fetched_at"]) == ["2026-12-06T18:11:31+00:00", "2026-12-06T18:12:31+00:00"]


def test_line_fit_recovers_known_line():
    x = np.array([0.0, 1, 2, 3, 4])
    y = 2 + 3 * x                                         # exact line, no noise
    fit = analyse.weighted_line_fit(x, y, np.ones_like(x))
    assert abs(fit["a"] - 2) < 1e-9 and abs(fit["b"] - 3) < 1e-9
    assert fit["chi2"] < 1e-12 and fit["ndf"] == 3


def test_haversine_one_degree_latitude():
    # One degree of latitude is about 111.2 km.
    assert abs(analyse.haversine_m(54.0, 25.0, 55.0, 25.0) - 111_195) < 100


def test_trip_mean_stats_weights_trips_not_readings():
    # Trip A has 3 readings of 10 s, trip B one reading of 70 s: the mean over trips is 40 s.
    df = pd.DataFrame({"g": ["x"] * 4, "trip_key": ["A", "A", "A", "B"], "delay_s": [10, 10, 10, 70]})
    out = analyse.trip_mean_stats(df, "delay_s", ["g"])
    assert out.loc["x", "mean"] == 40 and out.loc["x", "trips"] == 2
