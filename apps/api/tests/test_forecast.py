"""Live flood trigger: the same rule as the hindcast (>= 80 mm in a 24 h window starting 24 h ahead)."""

from __future__ import annotations

from ellanga_api.routes.geo import flood_trigger


def _points(rain: dict[int, float], hours: int = 240) -> list[dict]:  # type: ignore[type-arg]
    return [{"hours": [{"time": f"h{i}", "rain_mm": rain.get(i, 0.0)} for i in range(hours)]}]


def test_quiet_forecast_does_not_trigger() -> None:
    t = flood_trigger(_points({i: 0.5 for i in range(240)}))
    assert t["available"] and t["heavy_rain_start"] is None and not t["active_now"]


def test_heavy_rain_in_three_days_starts_the_plan_a_day_before() -> None:
    t = flood_trigger(_points({i: 4.0 for i in range(60, 84)}))  # 96 mm between hours 60 and 84
    assert t["heavy_rain_start"] == "h56"  # first 24 h window reaching 80 mm
    assert t["plan_start"] == "h32" and t["active_now"] is False


def test_heavy_rain_tomorrow_starts_the_plan_now() -> None:
    t = flood_trigger(_points({i: 5.0 for i in range(10, 30)}))
    assert t["active_now"] is True and t["plan_start"] == "h0"
