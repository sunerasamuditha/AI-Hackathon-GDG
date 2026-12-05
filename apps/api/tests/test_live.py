"""Live mode from recorded weather (no network): radar start, spin-up, forecast alignment, publishing."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from ellanga_api.basin.live import COLOMBO, build_live_window, compute_live
from ellanga_hydrology.basin import BasinRegistry

DATA = Path(__file__).resolve().parents[3] / "pipeline" / "basin" / "data"
NOW = dt.datetime(2026, 11, 10, 6, 0)  # inside the recorded "recent" weather window, after a radar pass


def _recorded_open_meteo(registry: BasinRegistry) -> dict:
    w = registry.weather["recent"]
    return {
        "time": w["time"],
        "points": [{"precipitation_mm": p["precipitation_mm"], "et0_mm": p["et0_mm"]} for p in w["points"]],
    }


@pytest.fixture(scope="module")
def registry() -> BasinRegistry:
    return BasinRegistry.load(DATA)


def test_live_scenario_starts_now_from_radar_and_closes_the_water_balance(registry: BasinRegistry) -> None:
    scenario, result, info = compute_live(registry, _recorded_open_meteo(registry), None, NOW)
    assert scenario.start_iso == NOW.isoformat(timespec="minutes")
    assert scenario.hours == 240 and len(scenario.time_iso) == 241
    assert info["initial_sources"].get("satellite", 0) > 100, "most tanks should start from the radar pass"
    assert scenario.spinup.get("hours", 0) > 0, "the radar pass is before now: the model runs forward to now"
    assert abs(float(result["metrics"]["mass_balance_error_m3"])) < 1.0
    assert info["forecast_source"] == "Open-Meteo forecast"
    if result["metrics"]["trigger_h"] is None:  # a quiet forecast never opens a gate
        assert all(v["notch_plan"] == 0 for v in result["tanks"].values())


def test_google_forecast_is_split_across_sri_lankan_half_hours(registry: BasinRegistry) -> None:
    om = _recorded_open_meteo(registry)
    grid = registry.weather["ditwah"]["points"]
    start_utc = NOW - COLOMBO - dt.timedelta(hours=1)
    hours = [
        {"time": (start_utc + dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ"), "rain_mm": 2.0}
        for h in range(260)
    ]
    google = {"points": [{"lat": grid[4]["lat"], "lon": lon, "hours": hours} for lon in (80.43, 80.52, 80.6)]}
    window, source = build_live_window(grid, om, google, NOW)
    assert source == "Google Maps Platform Weather API"
    i_now = window["time"].index(NOW.isoformat(timespec="minutes"))
    # a constant 2 mm/h forecast stays 2 mm in every local hour (half of each overlapping UTC hour)
    rain = window["points"][0]["precipitation_mm"]
    assert all(abs(rain[i] - 2.0) < 1e-9 for i in range(i_now, i_now + 200))
    # before now, the recorded rain is kept
    assert window["points"][0]["precipitation_mm"][:i_now] == om["points"][0]["precipitation_mm"][:i_now]


def test_live_is_published_to_the_basin_service(tmp_path: Path) -> None:
    from ellanga_api.basin.service import BasinService

    svc = BasinService(DATA, tmp_path)
    with pytest.raises(KeyError):
        svc.scenario("live")
    scenario, result, info = compute_live(svc.registry, _recorded_open_meteo(svc.registry), None, NOW)
    svc.set_live(scenario, result, info)
    keys = [s["key"] for s in svc.scenarios_list()]
    assert "live" in keys
    payload = svc.scenario_payload("live")
    assert payload["live"]["forecast_source"] == "Open-Meteo forecast"
    tid = next(iter(svc.registry.specs))
    assert svc.tank_payload(tid, "live")["scenario"]["key"] == "live"


def test_live_route_says_when_it_is_not_ready(client) -> None:  # type: ignore[no-untyped-def]
    r = client.get("/api/scenarios/live")
    assert r.status_code == 404
    assert "Live mode is still being prepared" in r.json()["detail"]


def test_only_the_scheduler_can_refresh(client) -> None:  # type: ignore[no-untyped-def]
    from ellanga_api.routes.live import scheduler_allowed

    # Live mode is off in the test app, so the route says so before anything else
    assert client.post("/api/live/refresh").status_code == 404
    url, sa = "https://example.run.app", "sa@example.iam.gserviceaccount.com"
    assert not scheduler_allowed(None, url, sa)
    assert not scheduler_allowed("Bearer not-a-token", url, sa)
    assert not scheduler_allowed("Bearer x", url, "")


def test_live_rebuilds_in_the_request_only_when_stale(tmp_path: Path) -> None:
    from ellanga_api.basin.live import LiveService
    from ellanga_api.basin.service import BasinService

    live = LiveService(BasinService(DATA, tmp_path), refresh_s=3 * 3600)
    calls: list[int] = []

    def fake_refresh() -> None:
        calls.append(1)
        live.status = {"state": "ready", "updated_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}

    live._refresh = fake_refresh  # type: ignore[method-assign]
    live.ensure_fresh()  # never built: builds now
    live.ensure_fresh()  # fresh: no rebuild
    assert calls == [1]
    old = (dt.datetime.now(dt.UTC) - dt.timedelta(hours=4)).isoformat(timespec="seconds")
    live.status = {"state": "ready", "updated_utc": old}
    live.ensure_fresh()  # older than the interval: rebuilds
    assert calls == [1, 1]
