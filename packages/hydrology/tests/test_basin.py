"""Basin-scale hydrology: exact weir recession, mass balance on the real registry, scenario inputs."""

from __future__ import annotations

from pathlib import Path

from ellanga_hydrology.basin import BasinRegistry, build_scenario, simulate
from ellanga_hydrology.thirappane import (
    THIRAPPANE_TANKS,
    spill_volume_m3,
    spillway_weir_m3s,
    storage_to_level_m,
)

DATA = Path(__file__).resolve().parents[3] / "pipeline" / "basin" / "data"


def _spec():  # type: ignore[no-untyped-def]
    return list(THIRAPPANE_TANKS.values())[0] if isinstance(THIRAPPANE_TANKS, dict) else THIRAPPANE_TANKS[0]


def test_spill_matches_fine_explicit_integration() -> None:
    spec = _spec()
    v0 = spec.capacity_m3 + 0.4 * spec.fsl_area_ha * 10_000.0
    v = v0
    for _ in range(60_000):  # 600 s in 0.01 s steps
        v -= min(spillway_weir_m3s(spec, storage_to_level_m(spec, v)) * 0.01, v - spec.capacity_m3)
    assert abs(spill_volume_m3(spec, v0, 600.0) - (v0 - v)) / (v0 - v) < 0.005


def test_spill_is_bounded_by_the_surplus() -> None:
    spec = _spec()
    surplus = 5_000.0
    assert spill_volume_m3(spec, spec.capacity_m3 + surplus, 1e12) <= surplus + 1e-6
    assert spill_volume_m3(spec, spec.capacity_m3 * 0.9, 3600.0) == 0.0


def test_registry_simulation_conserves_mass_without_spikes() -> None:
    reg = BasinRegistry.load(DATA)
    scenario = build_scenario(reg, "ditwah_2025")
    res = simulate(reg, scenario, None)
    assert abs(res.cascade_mass_balance_error_m3) < 1.0
    # Regression: the explicit spill update once produced >1,000 m³/s spikes on small tanks.
    total_catchment = {t["id"]: t["total_catchment_km2"] for t in reg.raw["tanks"]}
    for tid, spec in reg.specs.items():
        if spec.fsl_area_ha < 30 and total_catchment[tid] < 10:
            assert res.peak_spill_m3s[tid] < 200.0, tid
