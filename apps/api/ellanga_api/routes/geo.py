"""Geo routes: live rainfall forecast (Google Maps Platform Weather API) and Earth Engine map layers."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/api", tags=["geo"])

WEATHER_URL = "https://weather.googleapis.com/v1/forecast/hours:lookup"
FORECAST_TTL_S = 1800.0
_forecast_cache: dict[str, Any] = {"at": 0.0, "data": None}
_forecast_lock = threading.Lock()


def _fetch_point(client: httpx.Client, api_key: str, lat: float, lon: float, hours: int) -> dict[str, Any]:
    """Hourly forecast for one point, following Weather API pagination (24 hours per page)."""
    series: list[dict[str, Any]] = []
    token = None
    for _ in range(20):
        params: dict[str, Any] = {
            "location.latitude": lat,
            "location.longitude": lon,
            "hours": hours,
            "pageSize": 240,
        }
        if token:
            params["pageToken"] = token
        resp = client.get(WEATHER_URL, params=params, headers={"X-Goog-Api-Key": api_key})  # never in the URL
        resp.raise_for_status()
        body = resp.json()
        for h in body.get("forecastHours", []):
            precip = h.get("precipitation", {})
            series.append(
                {
                    "time": h["interval"]["startTime"],
                    "rain_mm": float(precip.get("qpf", {}).get("quantity", 0.0) or 0.0),
                    "rain_prob_pct": precip.get("probability", {}).get("percent"),
                    "condition": h.get("weatherCondition", {}).get("description", {}).get("text"),
                    "temp_c": h.get("temperature", {}).get("degrees"),
                }
            )
        token = body.get("nextPageToken")
        if not token or len(series) >= hours:
            break
    return {"lat": lat, "lon": lon, "hours": series[:hours]}


def fetch_forecast(api_key: str, points: list[tuple[float, float]], hours: int = 240) -> dict[str, Any]:
    """Hourly precipitation forecast for each point; points are fetched in parallel."""
    with httpx.Client(timeout=20.0) as client, ThreadPoolExecutor(max_workers=len(points)) as pool:
        out = list(pool.map(lambda pt: _fetch_point(client, api_key, pt[0], pt[1], hours), points))
    return {"provider": "Google Maps Platform Weather API", "fetched_epoch": time.time(), "points": out}


HEAVY_RAIN_24H_MM = 80.0  # same rule as the hindcast planner (basin/planning.py)


def flood_trigger(points: list[dict[str, Any]]) -> dict[str, Any]:
    """Would Ellanga start its flood plan now? Same rule as the hindcast: >= 80 mm in a 24 h window
    that begins 24-48 h ahead. Uses the basin mean of the forecast points."""
    n = min(len(p["hours"]) for p in points) if points else 0
    if n < 48:
        return {"threshold_mm_24h": HEAVY_RAIN_24H_MM, "available": False}
    mean = [sum(p["hours"][i]["rain_mm"] for p in points) / len(points) for i in range(n)]
    times = [points[0]["hours"][i]["time"] for i in range(n)]
    window = [sum(mean[i : i + 24]) for i in range(n - 23)]
    peak_i = max(range(len(window)), key=lambda i: window[i])
    first = next((i for i, w in enumerate(window) if w >= HEAVY_RAIN_24H_MM), None)
    return {
        "available": True,
        "threshold_mm_24h": HEAVY_RAIN_24H_MM,
        "max_24h_mm": round(window[peak_i], 1),
        "max_24h_start": times[peak_i],
        "heavy_rain_start": times[first] if first is not None else None,
        # the plan starts when the heavy 24 h window is 24 h ahead; if it is already closer, it starts now
        "plan_start": (times[max(0, first - 24)] if first is not None else None),
        "active_now": first is not None and first <= 24,
    }


def get_forecast(settings: Any, basin: Any) -> dict[str, Any]:
    """Ten-day hourly rainfall forecast across the basin (west, centre, east), cached for 30 minutes."""
    if not settings.weather_api_key:
        raise RuntimeError("Live forecast is not configured on this server.")
    with _forecast_lock:
        if _forecast_cache["data"] and time.time() - _forecast_cache["at"] < FORECAST_TTL_S:
            return _forecast_cache["data"]
    w, s, e, n = basin.registry.raw["study_area"]["bbox"]
    mid = (s + n) / 2
    points = [(round(mid, 4), round(w + (e - w) * f, 4)) for f in (0.2, 0.5, 0.8)]
    data = fetch_forecast(settings.weather_api_key, points)
    data["next_72h_mm"] = [round(sum(h["rain_mm"] for h in p["hours"][:72]), 1) for p in data["points"]]
    data["trigger"] = flood_trigger(data["points"])
    with _forecast_lock:
        _forecast_cache.update(at=time.time(), data=data)
    return data


@router.get("/forecast")
def forecast(request: Request) -> dict[str, Any]:
    """Ten-day hourly rainfall forecast across the basin (west, centre, east), cached for 30 minutes."""
    settings = request.app.state.settings
    if not settings.weather_api_key:
        raise HTTPException(status_code=503, detail="Live forecast is not configured on this server.")
    try:
        return get_forecast(settings, request.app.state.basin)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"The weather service did not answer ({type(exc).__name__})."
        ) from exc
