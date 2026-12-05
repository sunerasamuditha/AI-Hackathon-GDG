"""Regression tests: the implicit spill step reaches the weir equilibrium at any step length, and radar
starting levels use only passes from before a replay, capped at the mapped water-spread area."""

from __future__ import annotations

import math
from pathlib import Path

from ellanga_contracts.models import TankStaticSpec
from ellanga_hydrology.basin import RADAR_KEYS, BasinRegistry, _local_hour_after, radar_full_extent_ha
from ellanga_hydrology.thirappane import WEIR_COEFF_CW, spill_volume_implicit_m3, spill_volume_m3

ROOT = Path(__file__).resolve().parents[3]


def small_tank() -> TankStaticSpec:
    reg = BasinRegistry.load(ROOT / "pipeline" / "basin" / "data")
    spec = next(s for s in reg.specs.values() if s.size_class == "minor")
    # A 1 ha village tank with a 14 m wana: the case where splitting understated the head by ~0.44 m
    return spec.model_copy(update={"fsl_area_ha": 1.0, "spill_width_m": 14.0, "capacity_m3": 10_000.0})


def run_to_steady(spec: TankStaticSpec, q_in: float, dt: float, spill_fn) -> float:  # type: ignore[no-untyped-def]
    """Head over the crest after many steps of steady inflow q_in, sampled at the end of each step."""
    storage = spec.capacity_m3
    for _ in range(400):
        storage += q_in * dt
        storage -= spill_fn(spec, storage, dt)
    return (storage - spec.capacity_m3) / (spec.fsl_area_ha * 10_000.0)


def test_implicit_spill_reaches_the_weir_equilibrium_at_any_step() -> None:
    spec = small_tank()
    q_in = 15.0
    h_eq = (q_in / (WEIR_COEFF_CW * spec.spill_width_m)) ** (2.0 / 3.0)
    for dt in (60.0, 900.0, 3600.0):
        h = run_to_steady(spec, q_in, dt, spill_volume_implicit_m3)
        assert math.isclose(h, h_eq, rel_tol=1e-3), (dt, h, h_eq)
    # The split scheme it replaced reads the level after the recession: far below equilibrium at 15 minutes
    assert run_to_steady(spec, q_in, 900.0, spill_volume_m3) < h_eq - 0.3


def test_implicit_spill_conserves_mass_and_never_drains_below_fsl() -> None:
    spec = small_tank()
    for excess in (0.0, 1.0, 500.0, 25_000.0):
        storage = spec.capacity_m3 + excess
        spill = spill_volume_implicit_m3(spec, storage, 900.0)
        assert 0.0 <= spill <= excess + 1e-9
        assert storage - spill >= spec.capacity_m3 - 1e-9


def test_radar_full_extent_is_causal_and_capped_at_the_mapped_area() -> None:
    reg = BasinRegistry.load(ROOT / "pipeline" / "basin" / "data")
    assert reg.satellite is not None and reg.satellite.get("s1_history"), "run step05 --only history"
    tid = next(t for t, s in reg.specs.items() if s.fsl_area_ha >= 10)
    spec = reg.specs[tid]
    before = radar_full_extent_ha(reg, tid, before="2025-11-24T00:00")
    anytime = radar_full_extent_ha(reg, tid)
    assert before is not None and anytime is not None
    assert before <= anytime + 1e-9  # later passes can only add to the maximum
    assert before <= spec.fsl_area_ha + 1e-9 and anytime <= spec.fsl_area_ha + 1e-9
    # Exactly the largest pass up to the replay start (from any radar series), never a later one
    start = "2025-11-24T00:00"
    earlier = [
        o["water_ha"]
        for k in RADAR_KEYS
        for o in reg.satellite.get(k, {}).get(tid, [])
        if _local_hour_after(o["time"]) <= start
    ]
    assert math.isclose(before, min(max(earlier), spec.fsl_area_ha))
