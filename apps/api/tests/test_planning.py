"""Planning helpers: daily sluice turns, crop yield response and grounded AI facts."""

from __future__ import annotations

from types import SimpleNamespace

from ellanga_api.basin.planning import adaptive_schedule, relative_yield, rotation_schedule
from ellanga_hydrology.thirappane import THIRAPPANE_TANKS, orifice_discharge_m3s, storage_to_level_m


def _spec():  # type: ignore[no-untyped-def]
    return list(THIRAPPANE_TANKS.values())[0] if isinstance(THIRAPPANE_TANKS, dict) else THIRAPPANE_TANKS[0]


def test_adaptive_turns_meet_the_daily_target_as_the_level_falls() -> None:
    spec = _spec()
    target = 0.4 * spec.sluice_q_max_m3s
    hours = 24 * 10
    storages = [spec.capacity_m3 * (0.9 - 0.04 * (h // 24)) for h in range(hours)]  # level falling daily
    sched = adaptive_schedule(spec, target, storages, hours)
    delivered = sum(
        orifice_discharge_m3s(spec, storage_to_level_m(spec, storages[h]), n) * 3600
        for h, n in enumerate(sched)
    )
    assert abs(delivered - target * 3600 * hours) / (target * 3600 * hours) < 0.1


def test_fixed_turns_underdeliver_when_the_level_falls() -> None:
    """The bug the adaptive rota fixes: turns sized at full head deliver less as the tank drains."""
    spec = _spec()
    target = 0.4 * spec.sluice_q_max_m3s
    hours = 24 * 10
    storages = [spec.capacity_m3 * (0.6 - 0.04 * (h // 24)) for h in range(hours)]
    fixed = rotation_schedule(spec, target, hours)
    delivered = sum(
        orifice_discharge_m3s(spec, storage_to_level_m(spec, storages[h]), n) * 3600
        for h, n in enumerate(fixed)
    )
    assert delivered < 0.9 * target * 3600 * hours


def test_no_release_below_dead_storage() -> None:
    spec = _spec()
    storages = [spec.dead_storage_m3 * 0.5] * 48
    assert sum(adaptive_schedule(spec, 0.1, storages, 48)) == 0


def test_yield_response_follows_fao33() -> None:
    assert relative_yield(1.2, 1.0) == 1.0
    assert abs(relative_yield(0.5, 1.0) - (1 - 1.1 * 0.5)) < 1e-9  # paddy Ky 1.1
    assert abs(relative_yield(0.5, 0.0) - (1 - 0.9 * 0.5)) < 1e-9  # other field crops Ky 0.9
    assert relative_yield(0.0, 1.0) == 0.0


def test_eval_groundedness_matcher() -> None:
    """The evals and the runtime guard share one matcher (ellanga_api.ai.grounding)."""
    from ellanga_api.ai.grounding import grounded, numbers_in

    facts = numbers_in({"outflow": 12_893_111, "lead_h": 60, "note": "347.3 mm"})
    assert grounded(12.9, facts, decimals=1)  # "12.9 million m³"
    assert grounded(2.5, facts, decimals=1)  # 60 h written as 2.5 days
    assert grounded(347, facts)
    assert not grounded(999, facts)
    _ = SimpleNamespace  # keep import used for readers extending the tests
