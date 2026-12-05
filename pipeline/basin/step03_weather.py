"""Step 3: real hourly weather (Copernicus ERA5 via the Open-Meteo archive) on a 3x3 grid over the basin.

Windows:
  ditwah   2025-11-10 .. 2025-12-06  Cyclone Ditwah, from the radar pass before it (14 Nov) to the recession
  yala     2026-07-01 .. 2026-10-15  2026 Yala drought season
  recent   last ~60 days with archive data, used as antecedent conditions for Live mode
  ditwah_forecast  what weather models predicted 1, 2 and 3 days ahead (Open-Meteo Previous Runs API),
                   so plans are made with the forecast that existed at decision time

Each tank later reads the series of its nearest grid point. Output: data/weather_<window>.json
Licence: Open-Meteo (CC-BY 4.0) / Copernicus Climate Change Service ERA5.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASIN_BBOX, DATA_DIR, USER_AGENT, write_json  # noqa: E402

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
HOURLY = "precipitation,et0_fao_evapotranspiration,temperature_2m"


def grid_points() -> list[tuple[float, float]]:
    w, s, e, n = BASIN_BBOX
    lats = [round(s + (n - s) * f, 3) for f in (1 / 6, 1 / 2, 5 / 6)]
    lons = [round(w + (e - w) * f, 3) for f in (1 / 6, 1 / 2, 5 / 6)]
    return [(la, lo) for la in lats for lo in lons]


def fetch(name: str, start: str, end: str) -> None:
    pts = grid_points()
    params = {
        "latitude": ",".join(str(p[0]) for p in pts),
        "longitude": ",".join(str(p[1]) for p in pts),
        "start_date": start,
        "end_date": end,
        "hourly": HOURLY,
        "timezone": "Asia/Colombo",
    }
    resp = httpx.get(ARCHIVE, params=params, headers={"User-Agent": USER_AGENT}, timeout=120)
    resp.raise_for_status()
    payload = resp.json()
    series = payload if isinstance(payload, list) else [payload]
    out_points = []
    for (la, lo), s in zip(pts, series, strict=True):
        h = s["hourly"]
        precip = [float(x or 0.0) for x in h["precipitation"]]
        out_points.append(
            {
                "lat": la,
                "lon": lo,
                "era5_lat": s.get("latitude"),
                "era5_lon": s.get("longitude"),
                "elevation_m": s.get("elevation"),
                "precipitation_mm": precip,
                "et0_mm": [float(x or 0.0) for x in h["et0_fao_evapotranspiration"]],
                "temperature_c": [float(x) if x is not None else None for x in h["temperature_2m"]],
                "total_precip_mm": round(sum(precip), 1),
                "peak_24h_mm": round(
                    max(sum(precip[i : i + 24]) for i in range(max(1, len(precip) - 23))), 1
                ),
            }
        )
    write_json(
        DATA_DIR / f"weather_{name}.json",
        {
            "window": name,
            "start": start,
            "end": end,
            "timezone": "Asia/Colombo",
            "time": series[0]["hourly"]["time"],
            "provenance": {
                "provider": "Open-Meteo Historical Weather API (Copernicus ERA5 / ERA5-Land)",
                "url": str(resp.url),
                "fetched_utc": dt.datetime.now(dt.UTC).isoformat(),
                "licence": "CC-BY 4.0 (Open-Meteo), Copernicus C3S ERA5",
            },
            "points": out_points,
        },
    )
    tot = [p["total_precip_mm"] for p in out_points]
    pk = [p["peak_24h_mm"] for p in out_points]
    print(
        f"{name:7s} {start}..{end}: {len(series[0]['hourly']['time'])} h x {len(pts)} pts | "
        f"total mm {min(tot)}–{max(tot)} | peak 24h {min(pk)}–{max(pk)}"
    )


PREVIOUS_RUNS = "https://previous-runs-api.open-meteo.com/v1/forecast"


def fetch_previous_runs(name: str, start: str, end: str) -> None:
    """Archived forecasts issued 1-3 days before each hour (best-match model blend)."""
    pts = grid_points()
    hourly = (
        "precipitation,precipitation_previous_day1,precipitation_previous_day2,precipitation_previous_day3"
    )
    params = {
        "latitude": ",".join(str(p[0]) for p in pts),
        "longitude": ",".join(str(p[1]) for p in pts),
        "start_date": start,
        "end_date": end,
        "hourly": hourly,
        "timezone": "Asia/Colombo",
    }
    resp = httpx.get(PREVIOUS_RUNS, params=params, headers={"User-Agent": USER_AGENT}, timeout=120)
    resp.raise_for_status()
    payload = resp.json()
    series = payload if isinstance(payload, list) else [payload]
    points = []
    for (la, lo), s in zip(pts, series, strict=True):
        h = s["hourly"]
        points.append(
            {
                "lat": la,
                "lon": lo,
                **{k: [float(x or 0.0) for x in h[k]] for k in hourly.split(",")},
            }
        )
    write_json(
        DATA_DIR / f"weather_{name}.json",
        {
            "window": name,
            "start": start,
            "end": end,
            "timezone": "Asia/Colombo",
            "time": series[0]["hourly"]["time"],
            "provenance": {
                "provider": "Open-Meteo Previous Runs API (archived forecasts, best-match model blend)",
                "url": str(resp.url),
                "fetched_utc": dt.datetime.now(dt.UTC).isoformat(),
                "licence": "CC-BY 4.0 (Open-Meteo)",
            },
            "points": points,
        },
    )
    tot = {k: round(sum(sum(p[k]) for p in points) / len(points), 1) for k in hourly.split(",")}
    print(f"{name}: basin-mean totals (mm) {tot}")


def main() -> None:
    today = dt.date(2026, 12, 4)
    fetch("ditwah", "2025-11-10", "2025-12-06")
    fetch("yala", "2026-07-01", "2026-10-15")
    fetch("recent", (today - dt.timedelta(days=66)).isoformat(), (today - dt.timedelta(days=6)).isoformat())
    fetch_previous_runs("ditwah_forecast", "2025-11-20", "2025-12-06")


if __name__ == "__main__":
    main()
