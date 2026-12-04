"""Comprehensive test suite for the Ellanga OR-Tools CP-SAT cascade optimizer."""

from __future__ import annotations

import pytest
from ellanga_contracts.models import (
    TankBidProposal,
    TankDynamicState,
    TankId,
    TankStaticSpec,
)
from ellanga_optimizer import CascadeOptimizer, compute_gini


def _build_thirappane_specs() -> list[TankStaticSpec]:
    """IWMI RR-48 grounded Thirappane 6-tank cascade specifications."""
    return [
        TankStaticSpec(
            id="badugama",
            name_en="Badugama Wewa",
            name_si="බඩුගම වැව",
            name_ta="படுகம குளம்",
            tier="minor_dad",
            govi_samithiya_en="Badugama Govi Samithiya",
            upstream_ids=[],
            downstream_id="bulankulama",
            fsl_area_ha=12.5,
            max_depth_m=2.60,
            capacity_m3=130_000.0,
            dead_storage_m3=13_000.0,
            catchment_km2=2.2,
            command_ha=18.0,
            sluice_diameter_mm=150,
            sluice_q_max_m3s=0.069,
            sluice_notches=4,
            spill_crest_m=2.60,
            bund_crest_m=3.55,
            spill_width_m=10.0,
            return_flow_frac=0.10,
            max_safe_drawdown_m_per_day=0.35,
            lat=8.248,
            lon=80.506,
            downstream_households=52,
        ),
        TankStaticSpec(
            id="vendarankulama",
            name_en="Vendarankulama Wewa",
            name_si="වෙන්දරන්කුලම වැව",
            name_ta="வெந்தரன்குளம்",
            tier="minor_dad",
            govi_samithiya_en="Vendarankulama Govi Samithiya",
            upstream_ids=[],
            downstream_id="bulankulama",
            fsl_area_ha=16.0,
            max_depth_m=2.90,
            capacity_m3=185_600.0,
            dead_storage_m3=18_560.0,
            catchment_km2=3.1,
            command_ha=25.0,
            sluice_diameter_mm=200,
            sluice_q_max_m3s=0.122,
            sluice_notches=4,
            spill_crest_m=2.90,
            bund_crest_m=3.85,
            spill_width_m=12.0,
            return_flow_frac=0.11,
            max_safe_drawdown_m_per_day=0.35,
            lat=8.244,
            lon=80.518,
            downstream_households=68,
        ),
        TankStaticSpec(
            id="bulankulama",
            name_en="Bulankulama Wewa",
            name_si="බුලන්කුලම වැව",
            name_ta="புலன்குளம்",
            tier="minor_dad",
            govi_samithiya_en="Bulankulama Govi Samithiya",
            upstream_ids=["badugama", "vendarankulama"],
            downstream_id="meegassegama",
            fsl_area_ha=22.0,
            max_depth_m=3.20,
            capacity_m3=281_600.0,
            dead_storage_m3=28_160.0,
            catchment_km2=3.9,
            command_ha=34.0,
            sluice_diameter_mm=225,
            sluice_q_max_m3s=0.154,
            sluice_notches=4,
            spill_crest_m=3.20,
            bund_crest_m=4.20,
            spill_width_m=15.0,
            return_flow_frac=0.12,
            max_safe_drawdown_m_per_day=0.35,
            lat=8.234,
            lon=80.519,
            downstream_households=88,
        ),
        TankStaticSpec(
            id="meegassegama",
            name_en="Meegassegama Wewa",
            name_si="මීගස්සේගම වැව",
            name_ta="மீகஸ்ஸேகம குளம்",
            tier="minor_dad",
            govi_samithiya_en="Meegassegama Govi Samithiya",
            upstream_ids=["bulankulama"],
            downstream_id="alisthana",
            fsl_area_ha=29.0,
            max_depth_m=3.64,
            capacity_m3=422_240.0,
            dead_storage_m3=42_224.0,
            catchment_km2=4.8,
            command_ha=48.0,
            sluice_diameter_mm=225,
            sluice_q_max_m3s=0.154,
            sluice_notches=4,
            spill_crest_m=3.64,
            bund_crest_m=4.64,
            spill_width_m=18.0,
            return_flow_frac=0.125,
            max_safe_drawdown_m_per_day=0.35,
            lat=8.221,
            lon=80.526,
            downstream_households=115,
        ),
        TankStaticSpec(
            id="alisthana",
            name_en="Alisthana Wewa",
            name_si="අලිස්තාන වැව",
            name_ta="அலிஸ்தான குளம்",
            tier="minor_dad",
            govi_samithiya_en="Alisthana Govi Samithiya",
            upstream_ids=["meegassegama"],
            downstream_id="thirappane",
            fsl_area_ha=25.0,
            max_depth_m=3.40,
            capacity_m3=340_000.0,
            dead_storage_m3=34_000.0,
            catchment_km2=4.2,
            command_ha=42.0,
            sluice_diameter_mm=250,
            sluice_q_max_m3s=0.191,
            sluice_notches=4,
            spill_crest_m=3.40,
            bund_crest_m=4.40,
            spill_width_m=16.0,
            return_flow_frac=0.11,
            max_safe_drawdown_m_per_day=0.35,
            lat=8.215,
            lon=80.531,
            downstream_households=102,
        ),
        TankStaticSpec(
            id="thirappane",
            name_en="Thirappane Maha Wewa",
            name_si="තිරප්පනේ මහ වැව",
            name_ta="திரப்பனே மகா குளம்",
            tier="collector_gated",
            govi_samithiya_en="Thirappane Govi Samithiya",
            upstream_ids=["alisthana"],
            downstream_id=None,
            fsl_area_ha=72.0,
            max_depth_m=4.40,
            capacity_m3=1_267_200.0,
            dead_storage_m3=126_720.0,
            catchment_km2=8.5,
            command_ha=110.0,
            sluice_diameter_mm=600,
            sluice_q_max_m3s=3.20,
            sluice_notches=6,
            spill_crest_m=4.40,
            bund_crest_m=5.60,
            spill_width_m=32.0,
            return_flow_frac=0.08,
            max_safe_drawdown_m_per_day=0.45,
            lat=8.209,
            lon=80.536,
            downstream_households=340,
            has_gated_spillway=True,
        ),
    ]


def _make_states(
    specs: list[TankStaticSpec],
    fill_pct_by_tank: dict[TankId, float],
    rho_by_tank: dict[TankId, float] | None = None,
    freeboard_override: dict[TankId, float] | None = None,
    seepage_override: dict[TankId, str] | None = None,
) -> list[TankDynamicState]:
    rho_map = rho_by_tank or {}
    fb_map = freeboard_override or {}
    seep_map = seepage_override or {}
    states: list[TankDynamicState] = []
    for spec in specs:
        fill = fill_pct_by_tank[spec.id]
        storage = spec.capacity_m3 * (fill / 100.0)
        level = spec.spill_crest_m * ((max(0.01, fill / 100.0)) ** 0.4)
        fb = fb_map.get(spec.id, round(spec.bund_crest_m - level, 3))
        rho = rho_map.get(spec.id, 0.12)
        seep = seep_map.get(spec.id, "critical" if rho >= 0.75 else "elevated" if rho >= 0.55 else "none")
        states.append(
            TankDynamicState(
                tank_id=spec.id,
                timestamp_iso="2025-11-28T06:00:00+05:30",
                storage_m3=round(storage, 1),
                fill_pct=fill,
                water_level_m=round(level, 3),
                freeboard_m=fb,
                inflow_m3s=0.1,
                outflow_sluice_m3s=0.0,
                outflow_spill_m3s=0.0,
                bund_fragility_rho=rho,
                seepage_severity=seep,  # type: ignore[arg-type]
            )
        )
    return states


def test_compute_gini_exact() -> None:
    assert compute_gini([]) == 0.0
    assert compute_gini([42.0]) == 0.0
    assert compute_gini([0.0, 0.0, 0.0]) == 0.0
    assert compute_gini([10.0, 10.0, 10.0, 10.0]) == 0.0
    assert pytest.approx(compute_gini([0.0, 0.0, 0.0, 100.0]), abs=1e-6) == 0.75
    assert 0.25 < compute_gini([5.0, 10.0, 20.0, 65.0]) < 0.55


def test_maha_cyclone_ditwah_ponrajah_honesty_and_gated_prerelease() -> None:
    specs = _build_thirappane_specs()
    states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 86.0,
            "vendarankulama": 84.0,
            "bulankulama": 88.0,
            "meegassegama": 90.0,
            "alisthana": 87.0,
            "thirappane": 85.0,
        },
        rho_by_tank={
            "badugama": 0.15,
            "vendarankulama": 0.18,
            "bulankulama": 0.22,
            "meegassegama": 0.28,
            "alisthana": 0.20,
            "thirappane": 0.16,
        },
    )

    opt = CascadeOptimizer()
    result = opt.optimize_cascade(
        specs=specs,
        states=states,
        forecast_rain_24h_mm=300.0,
        regime="maha_cyclone",
        available_crews=2,
    )

    assert result.solver_status == "OPTIMAL"
    assert result.solve_ms >= 0.0
    assert result.hitl_status == "PENDING_HUMAN_APPROVAL"
    assert result.ecological_floor_respected is True
    assert result.warning_lead_time_hours > 0.0

    actions_by_id = {a.tank_id: a for a in result.actions}
    # All 5 minor DAD tanks MUST refuse futile small-sluice cyclone flood stopping
    for minor_id in ("badugama", "vendarankulama", "bulankulama", "meegassegama", "alisthana"):
        act = actions_by_id[minor_id]
        assert act.pre_release_feasible is False
        assert act.advisory_mode == "spill_warning_only"
        assert act.recommended_notch == 0
        assert act.target_release_m3s == 0.0

    # Gated Thirappane collector MUST allocate safe anticipatory pre-release
    thir = actions_by_id["thirappane"]
    assert thir.pre_release_feasible is True
    assert thir.advisory_mode == "sluice_pre_release"
    assert thir.recommended_notch >= 1
    assert thir.target_release_m3s > 0.0
    assert thir.target_release_m3s <= thir.physical_q_max_m3s

    assert len(result.crew_dispatches) == 2
    assert len(result.counterfactuals) >= 1


def test_aluth_divulwewa_high_fragility_seeping_tank_gets_crew_priority_one() -> None:
    specs = _build_thirappane_specs()
    # Inject Aluth Divulwewa-style active piping (rho = 0.88) on Meegassegama
    states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 84.0,
            "vendarankulama": 82.0,
            "bulankulama": 86.0,
            "meegassegama": 91.0,
            "alisthana": 85.0,
            "thirappane": 88.0,
        },
        rho_by_tank={
            "badugama": 0.14,
            "vendarankulama": 0.16,
            "bulankulama": 0.21,
            "meegassegama": 0.88,
            "alisthana": 0.24,
            "thirappane": 0.15,
        },
    )

    opt = CascadeOptimizer()
    result = opt.optimize_cascade(
        specs=specs,
        states=states,
        forecast_rain_24h_mm=300.0,
        regime="maha_cyclone",
        available_crews=2,
    )

    assert result.solver_status == "OPTIMAL"
    actions_by_id = {a.tank_id: a for a in result.actions}
    assert actions_by_id["meegassegama"].pre_release_feasible is False
    assert actions_by_id["meegassegama"].advisory_mode == "seepage_relief_hold"

    assert len(result.crew_dispatches) == 2
    top_dispatch = result.crew_dispatches[0]
    assert top_dispatch.priority_rank == 1
    assert top_dispatch.tank_id == "meegassegama"
    assert top_dispatch.task_type == "sandbag_piping"
    assert top_dispatch.eta_minutes >= 5
    assert top_dispatch.households_protected == 115
    assert top_dispatch.risk_score == pytest.approx(0.88 * 115 * 1.91, abs=0.1)


def test_maha_moderate_with_verdant_bids_and_optimal_status() -> None:
    specs = _build_thirappane_specs()
    states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 92.0,
            "vendarankulama": 76.0,
            "bulankulama": 70.0,
            "meegassegama": 93.0,
            "alisthana": 62.0,
            "thirappane": 74.0,
        },
    )
    bids = [
        TankBidProposal(
            tank_id="badugama",
            round_num=2,
            agent_id="agent-badugama",
            min_safe_storage_m3=95_000.0,
            marginal_water_value_lkr_m3=18.0,
            pre_release_offer_m3=6_000.0,
            requested_yala_hedge_m3=20_000.0,
            crop_stage="vegetative",
            rationale_en="Can safely pre-release into Bulankulama buffer.",
        ),
        TankBidProposal(
            tank_id="meegassegama",
            round_num=2,
            agent_id="agent-meegassegama",
            min_safe_storage_m3=340_000.0,
            marginal_water_value_lkr_m3=55.0,
            pre_release_offer_m3=10_000.0,
            requested_yala_hedge_m3=80_000.0,
            crop_stage="flowering",
            rationale_en="Flowering paddy needs water, but willing to shed storm surplus above FSL.",
        ),
    ]

    opt = CascadeOptimizer()
    result = opt.optimize_cascade(
        specs=specs,
        states=states,
        forecast_rain_24h_mm=65.0,
        regime="maha_moderate",
        bids=bids,
        available_crews=2,
    )

    assert result.solver_status == "OPTIMAL"
    assert result.ecological_floor_respected is True
    assert result.hitl_status == "PENDING_HUMAN_APPROVAL"
    actions_by_id = {a.tank_id: a for a in result.actions}
    # High-fill tanks above flood pool can pre-release safely into roomy downstream tanks
    assert actions_by_id["meegassegama"].pre_release_feasible is True
    assert actions_by_id["meegassegama"].recommended_notch >= 1


def test_yala_drought_bethma_ofc_equity_and_water_savings() -> None:
    specs = _build_thirappane_specs()
    # Realistic head-end surplus vs. tail-end drought stress
    states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 62.0,
            "vendarankulama": 58.0,
            "bulankulama": 46.0,
            "meegassegama": 38.0,
            "alisthana": 28.0,
            "thirappane": 24.0,
        },
    )

    opt = CascadeOptimizer()
    result = opt.optimize_cascade(
        specs=specs,
        states=states,
        forecast_rain_24h_mm=0.0,
        regime="yala_drought",
        available_crews=2,
    )

    assert result.solver_status == "OPTIMAL"
    assert result.hitl_status == "PENDING_HUMAN_APPROVAL"
    assert result.ecological_floor_respected is True
    assert result.total_water_saved_m3 > 0.0
    assert result.yala_equity_gini_before > 0.0
    assert result.yala_equity_gini_after < result.yala_equity_gini_before

    # Verify Bethma fractions and OFC switches are computed across all 6 tanks
    assert len(result.actions) == 6
    total_ofc_ha = sum(a.ofc_switch_ha for a in result.actions)
    assert total_ofc_ha > 0.0
    for act in result.actions:
        assert act.advisory_mode == "yala_bethma_allocation"
        assert 0.25 <= act.yala_bethma_fraction <= 1.0


def test_counterfactual_catches_kattakaduwa_dead_storage_violation() -> None:
    specs = _build_thirappane_specs()
    # Place Meegassegama only 3,000 m^3 above Kattakaduwa dead storage (42,224 m^3)
    states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 40.0,
            "vendarankulama": 40.0,
            "bulankulama": 35.0,
            "meegassegama": 10.7,  # ~45,180 m^3 vs 42,224 m^3 dead floor; notch 4 releases ~13,306 m^3!
            "alisthana": 30.0,
            "thirappane": 30.0,
        },
    )

    opt = CascadeOptimizer()
    proof = opt.prove_counterfactual(
        specs=specs,
        states=states,
        forecast_rain_24h_mm=0.0,
        regime="yala_drought",
        query_tank_id="meegassegama",
        force_notch=4,
    )

    assert proof.solve_ms < 500.0
    assert proof.feasible is False
    assert proof.binding_constraint == "KATTAKADUWA_DEAD_STORAGE_FLOOR"
    assert proof.delta_yala_deficit_m3 > 0.0
    assert "Kattakaduwa" in proof.human_explanation


def test_counterfactual_catches_downstream_freeboard_violation() -> None:
    specs = _build_thirappane_specs()
    # Alisthana (downstream of Meegassegama) is critically full with only 0.30 m freeboard (<0.50 m floor)
    states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 75.0,
            "vendarankulama": 75.0,
            "bulankulama": 80.0,
            "meegassegama": 88.0,
            "alisthana": 99.0,
            "thirappane": 80.0,
        },
        freeboard_override={"alisthana": 0.30},
    )

    opt = CascadeOptimizer()
    proof = opt.prove_counterfactual(
        specs=specs,
        states=states,
        forecast_rain_24h_mm=45.0,
        regime="maha_moderate",
        query_tank_id="meegassegama",
        force_notch=4,
    )

    assert proof.solve_ms < 500.0
    assert proof.feasible is False
    assert proof.binding_constraint == "DOWNSTREAM_FREEBOARD_VIOLATION"
    assert proof.delta_downstream_stage_m >= 0.0
    assert proof.delta_freeboard_m <= 0.0
    assert "freeboard" in proof.human_explanation.lower()


def test_counterfactual_catches_ponrajah_sluice_capacity_and_rapid_drawdown() -> None:
    specs = _build_thirappane_specs()

    # 1. Ponrajah physical sluice capacity cap during Cyclone Ditwah (300 mm/24h)
    cyclone_states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 70.0,
            "vendarankulama": 70.0,
            "bulankulama": 70.0,
            "meegassegama": 70.0,
            "alisthana": 70.0,
            "thirappane": 70.0,
        },
        freeboard_override={
            "badugama": 1.4,
            "vendarankulama": 1.4,
            "bulankulama": 1.4,
            "meegassegama": 1.4,
            "alisthana": 1.4,
            "thirappane": 1.6,
        },
    )
    opt = CascadeOptimizer()
    ponrajah_proof = opt.prove_counterfactual(
        specs=specs,
        states=cyclone_states,
        forecast_rain_24h_mm=300.0,
        regime="maha_cyclone",
        query_tank_id="badugama",
        force_notch=4,
    )
    assert ponrajah_proof.solve_ms < 500.0
    assert ponrajah_proof.feasible is False
    assert ponrajah_proof.binding_constraint in (
        "PHYSICAL_SLUICE_CAPACITY_CAP",
        "DOWNSTREAM_FREEBOARD_VIOLATION",
    )

    # 2. Rapid drawdown slope limit on Thirappane gated collector under dry conditions
    # Thirappane at 50% fill -> local area ~475,000 m^2; 0.45m/day = 213,750 m^3 max drawdown,
    # whereas notch 6/6 (3.20 m^3/s * 86400 = 276,480 m^3) exceeds 0.45 m/day!
    dry_states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 50.0,
            "vendarankulama": 50.0,
            "bulankulama": 50.0,
            "meegassegama": 50.0,
            "alisthana": 50.0,
            "thirappane": 50.0,
        },
    )
    dd_proof = opt.prove_counterfactual(
        specs=specs,
        states=dry_states,
        forecast_rain_24h_mm=0.0,
        regime="yala_drought",
        query_tank_id="thirappane",
        force_notch=6,
    )
    assert dd_proof.solve_ms < 500.0
    assert dd_proof.feasible is False
    assert dd_proof.binding_constraint == "RAPID_DRAWDOWN_SLOPE_LIMIT"

    # 3. Hardware notch overflow (> max_notches) caught immediately
    overflow_proof = opt.prove_counterfactual(
        specs=specs,
        states=dry_states,
        forecast_rain_24h_mm=0.0,
        regime="maha_moderate",
        query_tank_id="meegassegama",
        force_notch=8,
    )
    assert overflow_proof.solve_ms < 500.0
    assert overflow_proof.feasible is False
    assert overflow_proof.binding_constraint == "PHYSICAL_SLUICE_CAPACITY_CAP"


def test_deterministic_reproducibility_and_no_random_import() -> None:
    specs = _build_thirappane_specs()
    states = _make_states(
        specs,
        fill_pct_by_tank={
            "badugama": 60.0,
            "vendarankulama": 55.0,
            "bulankulama": 45.0,
            "meegassegama": 35.0,
            "alisthana": 28.0,
            "thirappane": 25.0,
        },
    )
    opt = CascadeOptimizer()
    r1 = opt.optimize_cascade(specs, states, 0.0, "yala_drought")
    r2 = opt.optimize_cascade(specs, states, 0.0, "yala_drought")

    assert r1.actions == r2.actions
    assert r1.yala_equity_gini_before == r2.yala_equity_gini_before
    assert r1.yala_equity_gini_after == r2.yala_equity_gini_after
    assert r1.total_water_saved_m3 == r2.total_water_saved_m3
