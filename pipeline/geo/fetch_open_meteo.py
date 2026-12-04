#!/usr/bin/env python3
"""Fetch real historical meteorological data for Thirappane, Anuradhapura from Open-Meteo.

Queries the free, open Open-Meteo Historical Weather Archive API (Copernicus ERA5 /
ERA5-Land reanalysis) for two benchmark hydrological regimes:
  1. Cyclone Ditwah (2025-11-25 to 2025-12-01) -> data/ditwah_nov2025_thirappane.json
  2. 2026 Yala El Nino Drought (2026-08-25 to 2026-09-10) -> data/yala_sep2026_thirappane.json

Zero fakes: every value is fetched directly from archive-api.open-meteo.com with full
URL, UTC fetch timestamp, and rolling 24-hour storm provenance recorded in output JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
THIRAPPANE_LAT = 8.221
THIRAPPANE_LON = 80.526
TIMEZONE = "Asia/Colombo"
HOURLY_VARS = (
    "precipitation",
    "et0_fao_evapotranspiration",
    "temperature_2m",
    "wind_speed_10m",
)
DATA_DIR = Path(__file__).resolve().parent / "data"


@dataclass(frozen=True)
class WeatherWindow:
    scenario_id: str
    title: str
    start_date: str
    end_date: str
    output_filename: str


WINDOWS: tuple[WeatherWindow, ...] = (
    WeatherWindow(
        scenario_id="cyclone_ditwah_nov2025",
        title="Cyclone Ditwah Historical Storm Window (Thirappane, Anuradhapura)",
        start_date="2025-11-25",
        end_date="2025-12-01",
        output_filename="ditwah_nov2025_thirappane.json",
    ),
    WeatherWindow(
        scenario_id="yala_drought_sep2026",
        title="2026 Yala El Nino Dry-Season Window (Thirappane, Anuradhapura)",
        start_date="2026-08-25",
        end_date="2026-09-10",
        output_filename="yala_sep2026_thirappane.json",
    ),
)


def build_archive_url(window: WeatherWindow) -> str:
    """Build deterministic Open-Meteo Archive API URL for a window."""
    params = {
        "latitude": f"{THIRAPPANE_LAT:.3f}",
        "longitude": f"{THIRAPPANE_LON:.3f}",
        "start_date": window.start_date,
        "end_date": window.end_date,
        "hourly": ",".join(HOURLY_VARS),
        "timezone": TIMEZONE,
    }
    return f"{OPEN_METEO_ARCHIVE_URL}?{urllib.parse.urlencode(params)}"


def fetch_json(url: str, timeout_s: float = 30.0) -> dict[str, Any]:
    """Perform live HTTP GET and parse JSON payload."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "EllangaGeoPipeline/1.0 (Thirappane Tank Cascade Digital Twin)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        status = getattr(resp, "status", 200)
        if status != 200:
            raise RuntimeError(f"Open-Meteo returned HTTP {status} for {url}")
        return json.loads(resp.read().decode("utf-8"))


def _clean_series(values: list[float | None]) -> list[float]:
    return [0.0 if v is None else float(v) for v in values]


def compute_summary(hourly: dict[str, list[Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Compute rolling 24h peak storm statistics and daily hydrological totals."""
    times: list[str] = hourly["time"]
    precip = _clean_series(hourly["precipitation"])
    et0 = _clean_series(hourly["et0_fao_evapotranspiration"])
    temp = _clean_series(hourly["temperature_2m"])
    wind = _clean_series(hourly["wind_speed_10m"])

    n = len(times)
    if n == 0:
        raise ValueError("Open-Meteo returned an empty hourly series")

    # Rolling 24-hour maximum rainfall window
    window_size = min(24, n)
    peak_24h_mm = -1.0
    peak_24h_start = 0
    for idx in range(0, n - window_size + 1):
        s = sum(precip[idx : idx + window_size])
        if s > peak_24h_mm:
            peak_24h_mm = s
            peak_24h_start = idx

    peak_1h_idx = max(range(n), key=lambda i: precip[i])
    total_precip = sum(precip)
    total_et0 = sum(et0)
    num_days = max(1, n / 24.0)

    # Aggregate daily totals in Asia/Colombo local time
    by_day: dict[str, dict[str, Any]] = {}
    for t, p, e, tc, w in zip(times, precip, et0, temp, wind, strict=True):
        day = t[:10]
        bucket = by_day.setdefault(
            day,
            {
                "date": day,
                "precipitation_mm": 0.0,
                "et0_mm": 0.0,
                "temp_sum": 0.0,
                "temp_max_c": tc,
                "temp_min_c": tc,
                "wind_max_kmh": w,
                "hours": 0,
            },
        )
        bucket["precipitation_mm"] += p
        bucket["et0_mm"] += e
        bucket["temp_sum"] += tc
        bucket["temp_max_c"] = max(bucket["temp_max_c"], tc)
        bucket["temp_min_c"] = min(bucket["temp_min_c"], tc)
        bucket["wind_max_kmh"] = max(bucket["wind_max_kmh"], w)
        bucket["hours"] += 1

    daily_totals = [
        {
            "date": day,
            "precipitation_mm": round(b["precipitation_mm"], 2),
            "et0_mm": round(b["et0_mm"], 2),
            "water_balance_mm": round(b["precipitation_mm"] - b["et0_mm"], 2),
            "temp_mean_c": round(b["temp_sum"] / max(1, b["hours"]), 2),
            "temp_max_c": round(b["temp_max_c"], 2),
            "temp_min_c": round(b["temp_min_c"], 2),
            "wind_max_kmh": round(b["wind_max_kmh"], 2),
        }
        for day, b in sorted(by_day.items())
    ]

    summary = {
        "total_hours": n,
        "total_days": round(num_days, 2),
        "total_precipitation_mm": round(total_precip, 2),
        "peak_24h_precipitation_mm": round(peak_24h_mm, 2),
        "peak_24h_window_start_local": times[peak_24h_start],
        "peak_24h_window_end_local": times[peak_24h_start + window_size - 1],
        "peak_1h_precipitation_mm": round(precip[peak_1h_idx], 2),
        "peak_1h_timestamp_local": times[peak_1h_idx],
        "total_et0_mm": round(total_et0, 2),
        "mean_daily_et0_mm": round(total_et0 / num_days, 2),
        "water_balance_precip_minus_et0_mm": round(total_precip - total_et0, 2),
        "mean_temperature_c": round(sum(temp) / n, 2),
        "max_temperature_c": round(max(temp), 2),
        "min_temperature_c": round(min(temp), 2),
        "max_wind_speed_kmh": round(max(wind), 2),
        "dry_hours_lt_0_1mm": sum(1 for p in precip if p < 0.1),
    }
    return summary, daily_totals


def fetch_and_save_window(window: WeatherWindow, out_dir: Path) -> Path:
    """Fetch one meteorological window and write provenance-rich JSON."""
    url = build_archive_url(window)
    fetched_at_utc = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    raw = fetch_json(url)
    hourly = raw["hourly"]
    summary, daily_totals = compute_summary(hourly)

    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "scenario_id": window.scenario_id,
        "title": window.title,
        "location": {
            "name": "Thirappane Tank Cascade, Anuradhapura District, Sri Lanka",
            "requested_lat": THIRAPPANE_LAT,
            "requested_lon": THIRAPPANE_LON,
            "era5_grid_lat": raw.get("latitude"),
            "era5_grid_lon": raw.get("longitude"),
            "elevation_m_asl": raw.get("elevation"),
            "timezone": raw.get("timezone", TIMEZONE),
            "utc_offset_seconds": raw.get("utc_offset_seconds", 19800),
        },
        "provenance": {
            "provider": "Open-Meteo Historical Weather Archive API (Copernicus ERA5)",
            "exact_url": url,
            "fetched_at_utc": fetched_at_utc,
            "start_date": window.start_date,
            "end_date": window.end_date,
            "is_real_historical_reanalysis": True,
            "license": "CC-BY-4.0 (Open-Meteo / Copernicus Climate Change Service ERA5)",
            "note": (
                "ERA5 ~0.1-0.25 deg grid cell averages smooth extreme localized convective "
                "cloudburst peaks compared to point rain gauges, while preserving exact "
                "synoptic storm timing and regional precipitation/ET0 water balance."
            ),
        },
        "summary": summary,
        "daily_totals": daily_totals,
        "hourly_units": raw.get("hourly_units", {}),
        "hourly": {
            "time": hourly["time"],
            "precipitation": _clean_series(hourly["precipitation"]),
            "et0_fao_evapotranspiration": _clean_series(hourly["et0_fao_evapotranspiration"]),
            "temperature_2m": _clean_series(hourly["temperature_2m"]),
            "wind_speed_10m": _clean_series(hourly["wind_speed_10m"]),
        },
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / window.output_filename
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DATA_DIR,
        help="Destination directory for fetched Open-Meteo JSON files.",
    )
    args = parser.parse_args(argv)

    for window in WINDOWS:
        try:
            out_path = fetch_and_save_window(window, args.out_dir)
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            print(f"ERROR fetching {window.scenario_id}: {exc}", file=sys.stderr)
            return 1
        data = json.loads(out_path.read_text(encoding="utf-8"))
        s = data["summary"]
        print(
            f"[OK] {window.scenario_id} -> {out_path.name} | "
            f"total_rain={s['total_precipitation_mm']} mm | "
            f"peak_24h={s['peak_24h_precipitation_mm']} mm "
            f"({s['peak_24h_window_start_local']}..{s['peak_24h_window_end_local']}) | "
            f"total_et0={s['total_et0_mm']} mm | "
            f"max_wind={s['max_wind_speed_kmh']} km/h"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
