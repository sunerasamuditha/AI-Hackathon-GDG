"""Comprehensive deterministic physics verification suite for ellanga-hydrology."""

from __future__ import annotations

import math

import pytest
from ellanga_contracts.models import SarObservation, TankId
from ellanga_hydrology import (
    THIRAPPANE_TANKS,
    TOPOLOGICAL_ORDER,
    VERIFIED_DITWAH_72H_RAIN_MM_HR,
    CascadeHydrologyEngine,
    area_ha_to_storage_m3,
    build_tank_state,
    compute_scs_cn_runoff_coeff,
    get_tank_specs_ordered,
    level_m_to_storage_m3,
    load_scenario,
    orifice_discharge_m3s,
    seepage_flow_m3s,
    spillway_weir_m3s,
    storage_to_area_ha,
    storage_to_level_m,
)


def test_thirappane_six_tank_topology_and_arumugam_bathymetry() -> None:
    """Verify exact 6-tank IWMI RR-48 topology, coordinates, linguistics, and Arumugam V=0.4*At*d."""
    assert TOPOLOGICAL_ORDER == [
        "badugama",
        "vendarankulama",
        "bulankulama",
        "meegassegama",
        "alisthana",
        "thirappane",
    ]
    specs = get_tank_specs_ordered()
    assert len(specs) == 6

    # Check exact topological parent/child links
    for idx, tid in enumerate(TOPOLOGICAL_ORDER):
        spec = THIRAPPANE_TANKS[tid]
        expected_up = [TOPOLOGICAL_ORDER[idx - 1]] if idx > 0 else []
        expected_down = TOPOLOGICAL_ORDER[idx + 1] if idx < len(TOPOLOGICAL_ORDER) - 1 else None
        assert spec.upstream_ids == expected_up
        assert spec.downstream_id == expected_down

        # Arumugam V = 0.4 * At * d & 12% Kattakaduwa dead-storage floor
        expected_cap = 0.4 * (spec.fsl_area_ha * 10_000.0) * spec.max_depth_m
        assert spec.capacity_m3 == pytest.approx(expected_cap, rel=1e-4)
        assert spec.dead_storage_m3 == pytest.approx(0.12 * spec.capacity_m3, rel=1e-4)

        # Authentic Sri Lankan Tamil (குளம், never Indian-Tamil ஏரி) & Sinhala (වැව)
        assert "වැව" in spec.name_si
        assert "குளம்" in spec.name_ta
        assert "ஏரி" not in spec.name_ta

        # Real Anuradhapura/Thirappane coordinates (~8.20-8.25N, 80.50-80.55E)
        assert 8.20 <= spec.lat <= 8.26
        assert 80.50 <= spec.lon <= 80.56

    # Key IWMI RR-48 domain facts
    assert THIRAPPANE_TANKS["badugama"].sar_weed_risk == "high"
    assert THIRAPPANE_TANKS["meegassegama"].return_flow_frac == pytest.approx(0.125)
    assert THIRAPPANE_TANKS["alisthana"].return_flow_frac == pytest.approx(0.028)
    assert THIRAPPANE_TANKS["thirappane"].tier == "collector_gated"
    assert THIRAPPANE_TANKS["thirappane"].has_gated_spillway is True
    assert THIRAPPANE_TANKS["thirappane"].sluice_q_max_m3s == pytest.approx(3.20)
    for minor_id in TOPOLOGICAL_ORDER[:-1]:
        assert THIRAPPANE_TANKS[minor_id].tier == "minor_dad"
        assert THIRAPPANE_TANKS[minor_id].has_gated_spillway is False


def test_bathymetry_bijections_and_hydraulic_formulas() -> None:
    """Storage <-> level and storage <-> area conversions are exact bijections; orifice/weir capped."""
    for spec in get_tank_specs_ordered():
        # Exact FSL anchor points
        assert storage_to_level_m(spec, spec.capacity_m3) == pytest.approx(spec.max_depth_m, rel=1e-9)
        assert storage_to_area_ha(spec, spec.capacity_m3) == pytest.approx(spec.fsl_area_ha, rel=1e-9)

        # Round-trip below and above FSL
        for frac in (0.05, 0.25, 0.65, 1.0, 1.18):
            vol = frac * spec.capacity_m3
            h = storage_to_level_m(spec, vol)
            a = storage_to_area_ha(spec, vol)
            assert level_m_to_storage_m3(spec, h) == pytest.approx(vol, rel=1e-7)
            assert area_ha_to_storage_m3(spec, a) == pytest.approx(vol, rel=1e-7)

        # Sluice discharge is 0 at notch 0, monotonic in notch, strictly capped at sluice_q_max_m3s
        assert orifice_discharge_m3s(spec, spec.max_depth_m, 0) == 0.0
        q_prev = 0.0
        for n in range(1, spec.sluice_notches + 1):
            q_n = orifice_discharge_m3s(spec, spec.max_depth_m, n)
            assert q_n > q_prev
            assert q_n <= spec.sluice_q_max_m3s + 1e-12
            q_prev = q_n
        # Even under heavy flood surcharge, physical barrel cap holds
        assert (
            orifice_discharge_m3s(spec, spec.bund_crest_m + 0.5, spec.sluice_notches)
            <= spec.sluice_q_max_m3s + 1e-12
        )

        # Broad-crested weir overflow Q = C_w * L * (h - h_FSL)^(3/2)
        assert spillway_weir_m3s(spec, spec.spill_crest_m) == 0.0
        dh = 0.40
        expected_q_spill = 1.70 * spec.spill_width_m * (dh**1.5)
        assert spillway_weir_m3s(spec, spec.spill_crest_m + dh) == pytest.approx(
            expected_q_spill, rel=1e-9
        )


def test_ponrajah_1984_small_sluice_physics_proof() -> None:
    """Prove quantitatively that 150-300 mm minor sluices drain <10% of 300 mm Cyclone Ditwah runoff."""
    engine = CascadeHydrologyEngine()

    for minor_id in ("badugama", "vendarankulama", "bulankulama", "meegassegama", "alisthana"):
        proof = engine.compute_small_sluice_physics_proof(minor_id, storm_rain_mm_24h=300.0)
        assert proof.can_sluice_prevent_spill is False
        assert proof.sluice_drain_pct_of_storm < 10.0
        assert proof.sluice_drain_pct_of_storm > 1.0
        assert proof.storm_to_capacity_ratio > 2.0

    # Specifically check 225 mm sluice tanks (vendarankulama, bulankulama, alisthana)
    v_proof = engine.compute_small_sluice_physics_proof("vendarankulama", storm_rain_mm_24h=300.0)
    assert v_proof.sluice_diameter_mm == 225
    assert v_proof.max_sluice_drain_24h_m3 == pytest.approx(0.154 * 86_400.0, rel=1e-4)
    assert v_proof.sluice_drain_pct_of_storm < 5.0

    # Contrast against gated Thirappane collector (3.20 m3/s -> ~276k m3/24h, >15% of local inflow)
    t_proof = engine.compute_small_sluice_physics_proof("thirappane", storm_rain_mm_24h=300.0)
    assert t_proof.max_sluice_drain_24h_m3 == pytest.approx(3.20 * 86_400.0, rel=1e-4)
    assert t_proof.sluice_drain_pct_of_storm > 15.0
    assert t_proof.sluice_drain_pct_of_capacity > 20.0


def test_upstream_spill_and_return_flow_cascading_conservation() -> None:
    """Verify upstream spill cascades badugama -> vendarankulama -> bulankulama with exact conservation."""
    engine = CascadeHydrologyEngine()
    start_iso = "2025-11-28T00:00:00+05:30"

    # Put badugama & vendarankulama near FSL, lower tanks with headroom; rain ONLY on badugama!
    initial = {
        tid: build_tank_state(
            THIRAPPANE_TANKS[tid],
            start_iso,
            storage_m3=fill * THIRAPPANE_TANKS[tid].capacity_m3,
            regime="maha_cyclone",
        )
        for tid, fill in (
            ("badugama", 0.98),
            ("vendarankulama", 0.96),
            ("bulankulama", 0.70),
            ("meegassegama", 0.60),
            ("alisthana", 0.60),
            ("thirappane", 0.55),
        )
    }

    rain_by_tank: dict[TankId, list[float]] = {tid: [0.0] * 12 for tid in TOPOLOGICAL_ORDER}
    rain_by_tank["badugama"] = [30.0] * 6 + [0.0] * 6

    res = engine.run_horizon(
        initial_states=initial,
        rainfall_series_mm_hr=rain_by_tank,
        sluice_notches_by_tank={"meegassegama": 4},  # Also test 12.5% return flow into alisthana!
        regime="maha_cyclone",
        dt_hours=1.0,
    )

    # 1. Spill wave propagates badugama -> vendarankulama -> bulankulama
    assert res.total_spill_volume_m3["badugama"] > 50_000.0
    assert res.total_spill_volume_m3["vendarankulama"] > 20_000.0
    assert res.first_spill_hour["badugama"] is not None
    assert res.first_spill_hour["vendarankulama"] is not None
    assert res.first_spill_hour["vendarankulama"] > res.first_spill_hour["badugama"]
    assert res.final_states["bulankulama"].storage_m3 > initial["bulankulama"].storage_m3 + 15_000.0

    # 2. Meegassegama 12.5% irrigation return flow couples cleanly into Alisthana
    expected_return = 0.125 * res.total_sluice_release_m3["meegassegama"]
    assert expected_return > 1_000.0
    assert res.total_return_flow_m3["alisthana"] == pytest.approx(expected_return, rel=1e-4)

    # 3. Exact non-negative storage and machine-precision mass conservation
    for step_states in res.trajectory:
        for tid in TOPOLOGICAL_ORDER:
            assert step_states[tid].storage_m3 >= 0.0
    for tid in TOPOLOGICAL_ORDER:
        assert abs(res.mass_balance_error_m3[tid]) < 1e-4
    assert abs(res.cascade_mass_balance_error_m3) < 1e-4


def test_scs_cn_runoff_and_nonlinear_seepage_physics() -> None:
    """Verify SCS-CN runoff bands (Maha vs Yala) and nonlinear seepage rise with bund_fragility_rho."""
    maha_low = compute_scs_cn_runoff_coeff(30.0, "maha_cyclone")
    maha_sat = compute_scs_cn_runoff_coeff(250.0, "maha_cyclone")
    yala_dry = compute_scs_cn_runoff_coeff(2.0, "yala_drought")
    yala_wet = compute_scs_cn_runoff_coeff(40.0, "yala_drought")

    assert 0.60 <= maha_low <= maha_sat <= 0.75
    assert 0.15 <= yala_dry <= yala_wet <= 0.30
    assert maha_low > yala_wet

    spec = THIRAPPANE_TANKS["meegassegama"]
    q_healthy = seepage_flow_m3s(spec, spec.capacity_m3, 0.10)
    q_mid = seepage_flow_m3s(spec, spec.capacity_m3, 0.50)
    q_critical = seepage_flow_m3s(spec, spec.capacity_m3, 0.85)

    # Nonlinear acceleration of piping seepage as fragility increases
    assert q_healthy > 0.0
    assert q_critical > 8.0 * q_healthy
    assert (q_critical - q_mid) > (q_mid - q_healthy)


def test_sar_assimilation_uncertainty_weighting_and_weed_flag() -> None:
    """SAR assimilation trusts low-uncertainty open water and attenuates weed-contaminated pixels."""
    engine = CascadeHydrologyEngine()
    ts = "2025-11-27T06:00:00+05:30"

    # Case 1: Clean Sentinel-1C pass on 68 ha Thirappane (low 10% uncertainty)
    th_spec = THIRAPPANE_TANKS["thirappane"]
    th_prior = build_tank_state(th_spec, ts, storage_m3=0.70 * th_spec.capacity_m3)
    th_obs = SarObservation(
        tank_id="thirappane",
        pass_iso="2025-11-27T00:35:00Z",
        satellite="Sentinel-1C",
        water_area_ha=storage_to_area_ha(th_spec, 0.85 * th_spec.capacity_m3),
        estimated_volume_m3=0.85 * th_spec.capacity_m3,
        uncertainty_pct=10.0,
        weed_interference_flag=False,
    )
    th_res = engine.assimilate_sar_observation(th_prior, th_obs, model_uncertainty_pct=18.0)

    assert th_res.weed_interference_flag is False
    assert th_res.kalman_gain > 0.60
    assert th_prior.storage_m3 < th_res.posterior_storage_m3 < th_obs.estimated_volume_m3
    assert th_res.lower_bound_m3 < th_res.posterior_storage_m3 < th_res.upper_bound_m3
    assert th_res.updated_state.telemetry_source == "sar_assimilated"
    assert th_res.updated_state.sar_last_pass_iso == th_obs.pass_iso

    # Case 2: Weed-contaminated 2.5 ha Badugama pass (38% uncertainty + weed_interference_flag=True)
    bd_spec = THIRAPPANE_TANKS["badugama"]
    bd_prior = build_tank_state(bd_spec, ts, storage_m3=0.82 * bd_spec.capacity_m3)
    bd_obs = SarObservation(
        tank_id="badugama",
        pass_iso="2025-11-27T00:35:00Z",
        satellite="Sentinel-1D",
        water_area_ha=storage_to_area_ha(bd_spec, 0.55 * bd_spec.capacity_m3),
        estimated_volume_m3=0.55 * bd_spec.capacity_m3,
        uncertainty_pct=38.0,
        weed_interference_flag=True,
    )
    bd_res = engine.assimilate_sar_observation(bd_prior, bd_obs, model_uncertainty_pct=14.0)

    assert bd_res.weed_interference_flag is True
    assert bd_res.effective_obs_uncertainty_pct > bd_obs.uncertainty_pct
    assert bd_res.kalman_gain < 0.15  # Weed-corrupted SAR barely pulls ODE prior
    assert bd_res.updated_state.degraded_mode is True
    assert bd_res.updated_state.trust_score <= 0.65
    assert bd_res.updated_state.sar_uncertainty_pct >= 30.0
    assert bd_res.lower_bound_m3 < bd_res.posterior_storage_m3 < bd_res.upper_bound_m3


def test_all_three_scenarios_simulate_realistically() -> None:
    """Verify Cyclone Ditwah 72h, Aluth Divulwewa Seepage, and Yala 2026 Drought end-to-end."""
    engine = CascadeHydrologyEngine()

    # 1. Cyclone Ditwah 72h (~310 mm peak 24h)
    ditwah = load_scenario("cyclone_ditwah_72h")
    assert ditwah.horizon_hours == 72
    peak_24h = max(
        sum(ditwah.rainfall_series_mm_hr[i : i + 24])
        for i in range(len(ditwah.rainfall_series_mm_hr) - 23)
    )
    assert 260.0 <= peak_24h <= 360.0
    # Verify fallback hydrograph exact peak 24h = 310 mm
    fallback_peak_24h = max(
        sum(VERIFIED_DITWAH_72H_RAIN_MM_HR[i : i + 24])
        for i in range(len(VERIFIED_DITWAH_72H_RAIN_MM_HR) - 23)
    )
    assert fallback_peak_24h == pytest.approx(310.0, abs=1e-6)

    ditwah_cmp = engine.compare_baseline_vs_coordinated(
        initial_states=ditwah.initial_states,
        rainfall_series_mm_hr=ditwah.rainfall_series_mm_hr,
        baseline_notches_by_tank=ditwah.recommended_baseline_notches,
        coordinated_notches_by_tank=ditwah.recommended_coordinated_notches,
        regime=ditwah.regime,
        dt_hours=ditwah.dt_hours,
        evap_mm_day=ditwah.evap_mm_day,
    )
    # Gated Thirappane collector improves freeboard & cuts terminal spill under coordinated pre-release
    assert ditwah_cmp.delta_min_freeboard_m["thirappane"] > 0.0
    assert ditwah_cmp.delta_spill_volume_m3["thirappane"] < 0.0
    assert ditwah_cmp.total_water_saved_m3 > 100_000.0
    assert abs(ditwah_cmp.baseline.cascade_mass_balance_error_m3) < 1e-3
    assert abs(ditwah_cmp.coordinated.cascade_mass_balance_error_m3) < 1e-3

    # 2. Aluth Divulwewa Seepage Emergency (Meegassegama high head + rho=0.84)
    seepage = load_scenario("aluth_divulwewa_seepage")
    assert seepage.initial_states["meegassegama"].seepage_severity == "critical"
    assert seepage.initial_states["meegassegama"].risk_level == "critical"

    seep_cmp = engine.compare_baseline_vs_coordinated(
        initial_states=seepage.initial_states,
        rainfall_series_mm_hr=seepage.rainfall_series_mm_hr,
        baseline_notches_by_tank=seepage.recommended_baseline_notches,
        coordinated_notches_by_tank=seepage.recommended_coordinated_notches,
        regime=seepage.regime,
        dt_hours=seepage.dt_hours,
        evap_mm_day=seepage.evap_mm_day,
    )
    # Coordinated head-relief drawdown lowers Meegassegama water level & total seepage volume
    assert (
        seep_cmp.coordinated.final_states["meegassegama"].water_level_m
        < seep_cmp.baseline.final_states["meegassegama"].water_level_m
    )
    assert (
        seep_cmp.coordinated.total_seepage_volume_m3["meegassegama"]
        < seep_cmp.baseline.total_seepage_volume_m3["meegassegama"]
    )
    assert abs(seep_cmp.coordinated.cascade_mass_balance_error_m3) < 1e-3

    # 3. Yala 2026 El Nino 30-day Drought (720h, 5.5 mm/day pan evap)
    yala = load_scenario("yala_2026_drought")
    assert yala.horizon_hours == 720
    assert yala.evap_mm_day == pytest.approx(5.5)
    for tid in ("badugama", "vendarankulama", "bulankulama", "meegassegama", "alisthana"):
        assert 25.0 <= yala.initial_states[tid].fill_pct <= 39.0

    assert yala.recommended_coordinated_schedule is not None
    yala_cmp = engine.compare_baseline_vs_coordinated(
        initial_states=yala.initial_states,
        rainfall_series_mm_hr=yala.rainfall_series_mm_hr,
        baseline_notches_by_tank=yala.recommended_baseline_notches,
        coordinated_notches_by_tank=yala.recommended_coordinated_schedule,
        regime=yala.regime,
        dt_hours=yala.dt_hours,
        evap_mm_day=yala.evap_mm_day,
    )
    # Rotational Bethma schedule delivers controlled irrigation while saving >300k m3 & protecting
    # the 12% Kattakaduwa dead-storage ecological floor across all 6 cascade tanks
    assert yala_cmp.total_water_saved_m3 > 300_000.0
    assert yala_cmp.coordinated.total_sluice_release_m3["meegassegama"] > 4_000.0
    assert yala_cmp.ecological_floor_respected_coordinated is True
    assert math.isfinite(yala_cmp.coordinated.cascade_mass_balance_error_m3)
    assert abs(yala_cmp.coordinated.cascade_mass_balance_error_m3) < 1e-3
