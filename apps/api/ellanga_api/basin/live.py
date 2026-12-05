"""Live mode: today's estimated level for every tank, and the next ten days.

Starting point: the latest Sentinel-1 radar pass in the satellite data (water area per tank, normalised by
the tank's largest radar-seen extent), run forward on the rain that has fallen since (Open-Meteo, hourly, on
the same 3x3 grid as the replays). Ahead: the Google Maps Platform Weather API hourly forecast, with
Open-Meteo for evaporation and as the fallback when the Weather API is unavailable. The flood plan runs on
that forecast with the same trigger as the replays. A background thread recomputes everything every few hours.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import httpx
from ellanga_hydrology.basin import RADAR_KEYS, BasinRegistry, build_scenario_from_meta

from ellanga_api.basin.planning import flood_plan

log = logging.getLogger("ellanga.live")

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
HORIZON_H = 240
COLOMBO = dt.timedelta(hours=5, minutes=30)
USER_AGENT = "ellanga-live/2.0 (research prototype)"


def latest_radar_pass(registry: BasinRegistry) -> str | None:
    """The most recent Sentinel-1 pass time (UTC, 'YYYY-MM-DDTHH:MMZ') in the satellite data."""
    sat = registry.satellite or {}
    times = [o["time"] for k in RADAR_KEYS for obs in sat.get(k, {}).values() for o in obs if "time" in o]
    return max(times) if times else None


def local_now_hour(now_utc: dt.datetime | None = None) -> dt.datetime:
    """The current hour in Sri Lanka time, as a naive datetime (the replays' hourly grid)."""
    t = (now_utc or dt.datetime.now(dt.UTC)) + COLOMBO
    return t.replace(minute=0, second=0, microsecond=0, tzinfo=None)


def fetch_open_meteo(
    points: Sequence[Mapping[str, float]], past_days: int, forecast_days: int = 11
) -> dict[str, Any]:
    """Hourly rain and reference evaporation per grid point: the past `past_days` days and the days ahead."""
    params = {
        "latitude": ",".join(str(p["lat"]) for p in points),
        "longitude": ",".join(str(p["lon"]) for p in points),
        "hourly": "precipitation,et0_fao_evapotranspiration",
        "past_days": max(1, min(92, past_days)),
        "forecast_days": forecast_days,
        "timezone": "Asia/Colombo",
    }
    resp = httpx.get(OPEN_METEO, params=params, headers={"User-Agent": USER_AGENT}, timeout=40)
    resp.raise_for_status()
    body = resp.json()
    series = body if isinstance(body, list) else [body]
    return {
        "time": series[0]["hourly"]["time"],
        "points": [
            {
                "precipitation_mm": [float(x or 0.0) for x in s["hourly"]["precipitation"]],
                "et0_mm": [float(x or 0.0) for x in s["hourly"]["et0_fao_evapotranspiration"]],
            }
            for s in series
        ],
    }


def _google_by_utc_hour(point: Mapping[str, Any]) -> dict[dt.datetime, float]:
    out: dict[dt.datetime, float] = {}
    for h in point.get("hours", []):
        t = dt.datetime.fromisoformat(h["time"].replace("Z", "+00:00")).astimezone(dt.UTC)
        out[t.replace(minute=0, second=0, microsecond=0, tzinfo=None)] = float(h.get("rain_mm") or 0.0)
    return out


def build_live_window(
    grid: Sequence[Mapping[str, float]],
    om: Mapping[str, Any],
    google: Mapping[str, Any] | None,
    now_local: dt.datetime,
    horizon_h: int = HORIZON_H,
) -> tuple[dict[str, Any], str]:
    """The 'live' weather window: Open-Meteo rain up to now, then the Google forecast (Open-Meteo where it has
    no value), with Open-Meteo evaporation throughout. Returns the window and the forecast source used.

    Sri Lanka is UTC+5:30, so each local hour takes half of each of the two UTC forecast hours it overlaps.
    """
    times = list(om["time"])
    now_iso = now_local.isoformat(timespec="minutes")
    if now_iso not in times:
        raise ValueError(f"Open-Meteo data does not cover the current hour {now_iso}")
    i_now = times.index(now_iso)
    end = min(len(times), i_now + horizon_h + 1)
    if end - i_now < horizon_h:
        raise ValueError("Open-Meteo forecast is shorter than the planning horizon")
    gpts = list((google or {}).get("points") or [])
    by_hour = [_google_by_utc_hour(p) for p in gpts]
    source = "Google Maps Platform Weather API" if by_hour and any(by_hour) else "Open-Meteo forecast"
    points = []
    for gp, om_pt in zip(grid, om["points"], strict=True):
        rain = list(om_pt["precipitation_mm"][:end])
        if by_hour and any(by_hour):
            # nearest Google forecast point by longitude (the basin is about 30 km across)
            j = min(range(len(gpts)), key=lambda k: abs(float(gpts[k]["lon"]) - float(gp["lon"])))
            g = by_hour[j]
            for i in range(i_now, end):
                local = dt.datetime.fromisoformat(times[i])
                first = (local - COLOMBO).replace(minute=0)
                halves = []
                for u in (first, first + dt.timedelta(hours=1)):
                    halves.append(0.5 * g[u] if u in g else 0.5 * om_pt["precipitation_mm"][i])
                rain[i] = round(sum(halves), 3)
        points.append(
            {
                "lat": gp["lat"],
                "lon": gp["lon"],
                "precipitation_mm": rain,
                "et0_mm": list(om_pt["et0_mm"][:end]),
            }
        )
    window = {
        "window": "live",
        "time": times[:end],
        "timezone": "Asia/Colombo",
        "provenance": {"past": "Open-Meteo (best-match models)", "forecast": source},
        "points": points,
    }
    return window, source


def live_meta(now_local: dt.datetime, pass_utc: str | None) -> dict[str, Any]:
    start = now_local.isoformat(timespec="minutes")
    when = pass_utc[:10] if pass_utc else "no recent pass"
    return {
        "title_en": "Live · next 10 days",
        "window": "live",
        "start": start,
        "hours": HORIZON_H,
        "regime": "maha_cyclone",
        "summary_en": (
            f"Today's estimated level for every tank (Sentinel-1 pass of {when}, run forward on the rain "
            "since) and the next ten days of the forecast."
        ),
        "default_fill": {"minor": 0.6, "medium": 0.6, "major": 0.6},
        "satellite_before": (
            (now_local - dt.timedelta(days=60)).date().isoformat(),
            (now_local + dt.timedelta(days=1)).date().isoformat(),
        ),
    }


def compute_live(
    registry: BasinRegistry,
    om: Mapping[str, Any],
    google: Mapping[str, Any] | None,
    now_local: dt.datetime,
) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """Build the live scenario and its flood plan from weather already fetched (no network here)."""
    grid = registry.weather["ditwah"]["points"]  # the 3x3 grid every tank's weather_point refers to
    window, source = build_live_window(grid, om, google, now_local)
    registry.weather["live"] = window
    pass_utc = latest_radar_pass(registry)
    scenario = build_scenario_from_meta(registry, "live", live_meta(now_local, pass_utc))
    result = flood_plan(registry, scenario, forecast=scenario.basin_rain_mm_hr, forecast_source=source)
    rain_ahead = scenario.basin_rain_mm_hr
    info = {
        "now_local": scenario.start_iso,
        "updated_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "radar_pass_utc": scenario.spinup.get("radar_pass_utc") or pass_utc,
        "spinup_hours": scenario.spinup.get("hours"),
        "rain_since_pass_mm": scenario.spinup.get("basin_rain_mm"),
        "forecast_source": source,
        "rain_next_72h_mm": round(sum(rain_ahead[:72]), 1),
        "rain_next_10d_mm": round(sum(rain_ahead), 1),
        "initial_sources": {
            s: sum(1 for v in scenario.initial_source.values() if v == s)
            for s in set(scenario.initial_source.values())
        },
    }
    return scenario, result, info


class LiveService:
    """Keeps Live mode current: fetch weather, rebuild the scenario and plan, publish to the BasinService."""

    def __init__(
        self,
        basin: Any,
        forecast_fn: Callable[[], dict[str, Any]] | None = None,
        refresh_s: float = 3 * 3600,
        after_refresh: Callable[[], None] | None = None,
        ee_project: str = "",
        radar_every_s: float = 12 * 3600,
    ) -> None:
        self.basin = basin
        self.forecast_fn = forecast_fn
        self.refresh_s = refresh_s
        self.after_refresh = after_refresh
        self.ee_project = ee_project
        self.radar_every_s = radar_every_s
        self._radar_at = 0.0
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._busy = threading.Lock()  # one refresh at a time (startup, visitor request, timer, scheduler)
        self._dirty = False  # new radar passes arrived: rebuild on the next request
        # Cloud Run (it sets K_SERVICE) throttles CPU between requests: build in requests there
        self.background_compute = not os.getenv("K_SERVICE")
        self.radar: dict[str, Any] = {"source": "dataset", "checked_utc": None, "new_observations": 0}
        self.status: dict[str, Any] = {"state": "starting", "updated_utc": None, "error": None}

    def refresh_radar(self) -> int:
        """Ask Earth Engine for Sentinel-1 passes the data does not have yet (at most every 12 hours)."""
        if not self.ee_project or time.time() - self._radar_at < self.radar_every_s:
            return 0
        self._radar_at = time.time()
        from ellanga_api.basin.radar import fetch_new_passes, merge_passes

        checked = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        try:
            n = merge_passes(self.basin.registry, fetch_new_passes(self.basin.registry, self.ee_project))
        except Exception as exc:  # keep the dataset's passes; say why in the status
            log.warning("Live mode: Earth Engine radar check failed: %s", exc)
            self.radar = {"source": "dataset", "checked_utc": checked, "error": str(exc)[:200]}
            self.status = {**self.status, "radar": dict(self.radar)}
            return 0
        self.radar = {"source": "earth_engine", "checked_utc": checked, "new_observations": n}
        self.status = {**self.status, "radar": dict(self.radar)}
        log.info("Live mode: Earth Engine radar check done, %d new tank observations", n)
        return n

    def refresh(self) -> None:
        if not self._busy.acquire(timeout=180):
            raise RuntimeError("another Live mode refresh is still running")
        try:
            self._refresh()
        finally:
            self._busy.release()

    def _refresh(self) -> None:
        registry: BasinRegistry = self.basin.registry
        now_local = local_now_hour()
        pass_utc = latest_radar_pass(registry)
        if pass_utc:
            passed = dt.datetime.strptime(pass_utc, "%Y-%m-%dT%H:%MZ") + COLOMBO
            past_days = (now_local - passed).days + 2
        else:
            past_days = 3
        om = fetch_open_meteo(registry.weather["ditwah"]["points"], past_days)
        google = None
        if self.forecast_fn is not None:
            try:
                google = self.forecast_fn()
            except Exception as exc:  # Open-Meteo's forecast is used instead
                log.warning("Live mode: Weather API unavailable, using Open-Meteo: %s", exc)
        t0 = time.perf_counter()
        scenario, result, info = compute_live(registry, om, google, now_local)
        info["radar"] = dict(self.radar)
        self.basin.set_live(scenario, result, info)
        self.status = {
            "state": "ready",
            "updated_utc": info["updated_utc"],
            "error": None,
            "compute_s": round(time.perf_counter() - t0, 1),
            "forecast_source": info["forecast_source"],
            "radar": dict(self.radar),
        }
        log.info("Live mode updated for %s (%s)", info["now_local"], info["forecast_source"])
        if self.after_refresh is not None:  # writing the live briefs: network-bound, so off the request path
            threading.Thread(target=self._after, name="live-after", daemon=True).start()

    def _after(self) -> None:
        try:
            self.after_refresh()  # type: ignore[misc]
        except Exception as exc:  # never let it affect Live mode itself
            log.warning("Live mode after-refresh step failed: %s", exc)

    def refresh_all(self) -> dict[str, Any]:
        """Weather and plan, then a radar check (and a second pass if radar found something new)."""
        self.refresh()
        if self.refresh_radar() > 0:
            self.refresh()
        return dict(self.status)

    def stale(self) -> bool:
        updated = self.status.get("updated_utc")
        if self._dirty or self.status.get("state") != "ready" or not updated:
            return True
        return (dt.datetime.now(dt.UTC) - dt.datetime.fromisoformat(updated)).total_seconds() > self.refresh_s

    def ensure_fresh(self, max_wait: float = 30.0) -> None:
        """Called when a visitor opens Live mode: rebuild now if the data is older than the refresh interval.

        Cloud Run gives a container CPU only while it serves a request, so the rebuild runs inside this
        request (a few seconds, at most once per interval). If another request is rebuilding, wait for it.
        """
        if not self.stale():
            return
        if not self._busy.acquire(timeout=max_wait):
            return  # someone else is rebuilding; serve what there is
        try:
            if self.stale():
                self._dirty = False
                self._refresh()
        except Exception as exc:  # serve the previous build and say why in the status
            log.warning("Live mode refresh in request failed: %s", exc)
            self.status = {**self.status, "error": str(exc)[:300]}
        finally:
            self._busy.release()

    def run_forever(self, first_wait: float = 0.0) -> None:
        if first_wait:
            self._wake.wait(first_wait)
            self._wake.clear()
        while not self._stop.is_set():
            try:
                if self.background_compute:
                    self.refresh_all()
                    wait = self.refresh_s
                else:
                    # Network-bound radar check only; the next visitor's request rebuilds if passes arrived
                    if self.refresh_radar() > 0:
                        self._dirty = True
                    wait = self.radar_every_s
            except Exception as exc:
                log.warning("Live mode refresh failed: %s", exc)
                self.status = {**self.status, "state": "error", "error": str(exc)[:300]}
                wait = 15 * 60
            self._wake.wait(wait)
            self._wake.clear()

    def start(self, first_wait: float = 0.0) -> None:
        threading.Thread(target=self.run_forever, args=(first_wait,), name="live-mode", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
