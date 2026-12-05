"""Deterministic Google OR-Tools CP-SAT optimizer for the Thirappane 6-tank cascade.

Implements hard physical and ecological invariants (Ponrajah 1984 orifice caps,
Kattakaduwa dead-storage floor, rapid-drawdown slope protection, and downstream
freeboard safety coupling), dual-regime Maha flood & Yala Bethma/OFC objectives,
combinatorial sandbag/bund-inspection crew routing, and sub-150ms counterfactual
proofs. Never uses pseudo-randomness and never authorizes autonomous gate action.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ellanga_contracts.models import (
    CascadeOptimizationResult,
    CounterfactualProof,
    CrewDispatchAssignment,
    RegimeMode,
    SluiceActionPlan,
    TankBidProposal,
    TankDynamicState,
    TankId,
    TankStaticSpec,
)
from ortools.sat.python import cp_model

SECONDS_PER_DAY = 86_400.0
CRITICAL_FREEBOARD_MM = 500  # 0.50 m hard downstream safety coupling threshold
COUPLING_TOLERANCE_M3 = 2  # integer-rounding allowance when comparing inflow against the no-release case
SEEPAGE_HOLD_RHO_THRESHOLD = 0.55
PONRAJAH_FUTILITY_RATIO = 3.0

# Yala agronomy & IWMI Dry-Zone conveyance constants (IWMI RR-48 / Dept. of Agriculture SL)
PADDY_NET_IRRIGATION_M3_PER_HA = 5_900.0
OFC_NET_IRRIGATION_M3_PER_HA = 2_000.0  # Mung bean, groundnut, sesame
UNCOORD_CONVEYANCE_LOSS = 0.60  # ~60% scattered-paddy loss -> 40% efficiency
CONSOL_CONVEYANCE_LOSS = 0.38  # ~38% Bethma consolidated loss -> 62% efficiency
PADDY_GROSS_UNCOORD_M3_PER_HA = round(PADDY_NET_IRRIGATION_M3_PER_HA / (1.0 - UNCOORD_CONVEYANCE_LOSS))
PADDY_GROSS_CONSOL_M3_PER_HA = round(PADDY_NET_IRRIGATION_M3_PER_HA / (1.0 - CONSOL_CONVEYANCE_LOSS))
OFC_GROSS_CONSOL_M3_PER_HA = round(OFC_NET_IRRIGATION_M3_PER_HA / (1.0 - CONSOL_CONVEYANCE_LOSS))
YALA_IRRIGATION_DAYS = 75.0
YALA_TRANSFER_DAYS = 14.0

# Realistic Thirappane-area response crew staging points along A9 / local road network
_CREW_ROSTER: tuple[tuple[str, float, float], ...] = (
    ("DAD-Alpha-1", 8.210, 80.538),  # Thirappane Agrarian Services Centre
    ("IRR-Bravo-2", 8.228, 80.520),  # Anuradhapura Irrigation Mobile Unit (North approach)
    ("ARMY-Charlie-3", 8.194, 80.548),  # SL Army Engineer / DMC rapid sandbag squad
    ("DMC-Delta-4", 8.238, 80.505),  # District Disaster Management Unit
)


def compute_gini(values: Sequence[float]) -> float:
    """Compute the deterministic Gini inequality coefficient in [0.0, 1.0]."""
    n = len(values)
    if n <= 1:
        return 0.0
    cleaned = sorted(max(0.0, float(v)) for v in values)
    total = sum(cleaned)
    if total <= 0.0:
        return 0.0
    weighted_sum = 0.0
    for idx, val in enumerate(cleaned, start=1):
        weighted_sum += (2 * idx - n - 1) * val
    gini = weighted_sum / (n * total)
    return max(0.0, min(1.0, round(gini, 6)))


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two WGS-84 coordinates."""
    r_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _normalize_specs(
    specs: Sequence[TankStaticSpec] | Mapping[TankId, TankStaticSpec],
) -> dict[TankId, TankStaticSpec]:
    if isinstance(specs, Mapping):
        return dict(specs)
    return {s.id: s for s in specs}


def _normalize_states(
    states: Sequence[TankDynamicState] | Mapping[TankId, TankDynamicState],
) -> dict[TankId, TankDynamicState]:
    if isinstance(states, Mapping):
        return dict(states)
    return {s.tank_id: s for s in states}


def _topological_order(
    specs_map: Mapping[TankId, TankStaticSpec],
) -> tuple[list[TankId], dict[TankId, list[TankId]], dict[TankId, TankId | None], dict[TankId, int]]:
    """Return upstream-to-downstream topological order, adjacency maps, and head depth."""
    tank_ids = list(specs_map.keys())
    upstreams: dict[TankId, list[TankId]] = {tid: [] for tid in tank_ids}
    downstream: dict[TankId, TankId | None] = {tid: None for tid in tank_ids}

    for tid, spec in specs_map.items():
        if spec.downstream_id is not None and spec.downstream_id in specs_map:
            downstream[tid] = spec.downstream_id
            if tid not in upstreams[spec.downstream_id]:
                upstreams[spec.downstream_id].append(tid)
        for uid in spec.upstream_ids:
            if uid in specs_map:
                if uid not in upstreams[tid]:
                    upstreams[tid].append(uid)
                if downstream[uid] is None:
                    downstream[uid] = tid

    in_deg: dict[TankId, int] = {tid: len(upstreams[tid]) for tid in tank_ids}
    queue: deque[TankId] = deque(tid for tid in tank_ids if in_deg[tid] == 0)
    order: list[TankId] = []
    depth: dict[TankId, int] = {tid: 0 for tid in tank_ids}

    while queue:
        curr = queue.popleft()
        order.append(curr)
        nxt = downstream[curr]
        if nxt is not None:
            depth[nxt] = max(depth[nxt], depth[curr] + 1)
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                queue.append(nxt)

    # Graceful fallback if malformed cyclic input is ever passed
    if len(order) < len(tank_ids):
        for tid in tank_ids:
            if tid not in order:
                order.append(tid)

    return order, upstreams, downstream, depth


def _local_surface_area_m2(spec: TankStaticSpec, state: TankDynamicState) -> float:
    """Instantaneous wetted surface area (m^2) derived from Arumugam V = 0.4 * A * d."""
    fsl_area_m2 = spec.fsl_area_ha * 10_000.0
    fill_ratio = max(0.25, min(1.20, state.storage_m3 / spec.capacity_m3))
    return fsl_area_m2 * (fill_ratio**0.6)


def _scs_cn_runoff_24h_m3(
    spec: TankStaticSpec,
    state: TankDynamicState,
    forecast_rain_24h_mm: float,
    regime: RegimeMode,
) -> float:
    """Compute 24h local catchment runoff + direct rain onto tank water surface (m^3).

    Uses SCS Curve Number calibrated for Sri Lanka's Dry Zone red-brown earth
    catchments (AMC-III saturated in Maha cyclone, AMC-II in moderate Maha,
    AMC-I dry in Yala drought) plus direct rainfall on current wetted surface.
    """
    rain_mm = max(0.0, float(forecast_rain_24h_mm))
    wetted_area_m2 = _local_surface_area_m2(spec, state)
    direct_rain_m3 = (rain_mm / 1000.0) * wetted_area_m2

    if regime == "maha_cyclone":
        cn = 88.0  # Saturated Maha cyclone antecedent moisture (AMC-III)
    elif regime == "maha_moderate":
        cn = 76.0  # Wet-season antecedent moisture (AMC-II)
    else:
        cn = 58.0  # Dry-season Yala soil deficit (AMC-I)

    retention_s_mm = (25_400.0 / cn) - 254.0
    initial_abstraction_mm = 0.2 * retention_s_mm
    if rain_mm > initial_abstraction_mm:
        runoff_mm = ((rain_mm - initial_abstraction_mm) ** 2) / (
            rain_mm - initial_abstraction_mm + retention_s_mm
        )
    else:
        runoff_mm = 0.0

    catchment_runoff_m3 = (runoff_mm / 1000.0) * (spec.catchment_km2 * 1_000_000.0)
    forecast_total_m3 = catchment_runoff_m3 + direct_rain_m3

    # Incorporate continuing observed baseflow without double-counting storm rain
    if rain_mm <= 0.0 and state.inflow_m3s > 0.0:
        return state.inflow_m3s * SECONDS_PER_DAY
    if state.inflow_m3s > 0.0:
        return max(forecast_total_m3, state.inflow_m3s * 3_600.0 * 6.0)
    return forecast_total_m3


def _evap_seep_24h_m3(spec: TankStaticSpec, state: TankDynamicState, regime: RegimeMode) -> float:
    """Daily pan evaporation + natural tank-bed seepage loss (m^3/day)."""
    wetted_area_m2 = _local_surface_area_m2(spec, state)
    if regime == "yala_drought":
        loss_mm_day = 7.5  # Dry-zone Yala pan evap (~6 mm) + minor seepage
    elif regime == "maha_moderate":
        loss_mm_day = 3.0
    else:
        loss_mm_day = 1.5
    return (loss_mm_day / 1000.0) * wetted_area_m2


def _surcharge_fraction(spec: TankStaticSpec) -> float:
    """Fraction of 24h volume excess above FSL retained as peak surcharge head."""
    # Broad-crested weir discharge at 0.5m reference head: Q = 1.7 * L * H^1.5
    q_weir_ref = 1.7 * spec.spill_width_m * (0.5**1.5)
    v_weir_24h = max(1.0, q_weir_ref * SECONDS_PER_DAY)
    frac = spec.capacity_m3 / (spec.capacity_m3 + 1.5 * v_weir_24h)
    return max(0.12, min(0.32, frac))


@dataclass(frozen=True)
class _TankPhysicsContext:
    """Precomputed integer-scaled physical parameters for one tank."""

    spec: TankStaticSpec
    state: TankDynamicState
    initial_storage_m3: int
    capacity_m3: int
    dead_storage_m3: int
    local_inflow_24h_m3: int
    evap_loss_24h_m3: int
    max_sluice_vol_24h_m3: int
    unit_notch_vol_m3: int
    local_area_m2: float
    max_drawdown_vol_m3: int
    effective_max_drawdown_m: float
    initial_fb_mm: int
    surcharge_pct: int
    wet_sluice_transfer_pct: int
    return_flow_pct: int
    ponrajah_cyclone_infeasible: bool
    seepage_hold_active: bool
    pre_release_feasible: bool
    inflow_to_sluice_ratio: float
    bid: TankBidProposal | None


@dataclass
class _CoreSolveOutput:
    """Internal result of a single CP-SAT cascade solve."""

    status_name: str
    solve_ms: float
    notches: dict[TankId, int]
    sluice_vols_m3: dict[TankId, int]
    end_storages_m3: dict[TankId, int]
    spill_vols_m3: dict[TankId, int]
    proj_fb_mm: dict[TankId, int]
    proj_level_m: dict[TankId, float]
    bethma_pct: dict[TankId, int]
    paddy_ha_d10: dict[TankId, int]
    ofc_ha_d10: dict[TankId, int]
    cascade_transfers_m3: dict[TankId, int]
    # Diagnostic slacks (non-zero only in relaxed counterfactual diagnostic solves)
    slack_dead_storage_m3: dict[TankId, int]
    slack_drawdown_m3: dict[TankId, int]
    slack_downstream_fb_mm: dict[TankId, int]
    slack_ponrajah: dict[TankId, int]
    slack_seepage: dict[TankId, int]


def _no_release_projection(
    order: Sequence[TankId], contexts: Mapping[TankId, Any], upstreams: Mapping[TankId, Sequence[TankId]]
) -> tuple[dict[TankId, int], dict[TankId, float]]:
    """Projected 24 h freeboard (mm) and spill (m³) of each tank with all sluices shut (linear model)."""
    spill: dict[TankId, float] = {}
    out: dict[TankId, int] = {}
    for tid in order:
        ctx = contexts[tid]
        inflow = sum(0.85 * spill[u] for u in upstreams[tid] if u in spill)
        raw = ctx.initial_storage_m3 + ctx.local_inflow_24h_m3 + inflow - ctx.evap_loss_24h_m3
        excess = max(0.0, raw - ctx.capacity_m3)
        spill[tid] = excess * (100 - ctx.surcharge_pct) / 100.0
        end = raw - spill[tid]
        m3_per_mm = max(1, int(round(ctx.local_area_m2 / 1000.0)))
        out[tid] = int(ctx.initial_fb_mm - (end - ctx.initial_storage_m3) / m3_per_mm)
    return out, spill


class CascadeOptimizer:
    """Deterministic OR-Tools CP-SAT optimizer for the Ellanga tank cascade."""

    def __init__(self, time_limit_s: float = 2.0) -> None:
        self.time_limit_s = time_limit_s

    def _build_physics_context(
        self,
        order: list[TankId],
        upstreams: Mapping[TankId, list[TankId]],
        specs_map: Mapping[TankId, TankStaticSpec],
        states_map: Mapping[TankId, TankDynamicState],
        forecast_rain_24h_mm: float,
        regime: RegimeMode,
        bids: Sequence[TankBidProposal] | None,
    ) -> dict[TankId, _TankPhysicsContext]:
        latest_bids: dict[TankId, TankBidProposal] = {}
        if bids:
            for bid in bids:
                prev = latest_bids.get(bid.tank_id)
                if prev is None or bid.round_num >= prev.round_num:
                    latest_bids[bid.tank_id] = bid

        # First pass: estimate nominal upstream storm spill for Ponrajah inflow ratio check
        est_uncontrolled_spill: dict[TankId, float] = {}
        contexts: dict[TankId, _TankPhysicsContext] = {}

        for tid in order:
            spec = specs_map[tid]
            state = states_map[tid]
            local_inflow = _scs_cn_runoff_24h_m3(spec, state, forecast_rain_24h_mm, regime)
            evap_loss = _evap_seep_24h_m3(spec, state, regime)
            up_spill_est = sum(0.85 * est_uncontrolled_spill.get(u, 0.0) for u in upstreams[tid])
            total_storm_inflow = local_inflow + up_spill_est

            est_excess = max(0.0, state.storage_m3 + total_storm_inflow - evap_loss - spec.capacity_m3)
            s_frac = _surcharge_fraction(spec)
            est_uncontrolled_spill[tid] = (1.0 - s_frac) * est_excess

            max_sluice_vol = spec.sluice_q_max_m3s * SECONDS_PER_DAY
            unit_vol = max(1, int(round(max_sluice_vol / spec.sluice_notches)))
            inflow_ratio = total_storm_inflow / max(1.0, max_sluice_vol)

            # Ponrajah 1984 sluice feasibility check for minor DAD tanks in Maha cyclone
            ponrajah_infeasible = (
                spec.tier == "minor_dad"
                and not spec.has_gated_spillway
                and regime == "maha_cyclone"
                and inflow_ratio > PONRAJAH_FUTILITY_RATIO
            )
            seepage_hold = state.bund_fragility_rho >= SEEPAGE_HOLD_RHO_THRESHOLD

            local_area = _local_surface_area_m2(spec, state)
            # Seeping bunds require stricter drawdown rate limits to prevent slope slump
            if seepage_hold:
                eff_max_dd = spec.max_safe_drawdown_m_per_day * max(0.25, 1.0 - state.bund_fragility_rho)
            else:
                eff_max_dd = spec.max_safe_drawdown_m_per_day
            max_dd_vol = max(1, int(math.floor(eff_max_dd * local_area)))

            # Check whether physical pre-release is feasible
            can_physically_release = (
                not ponrajah_infeasible
                and state.storage_m3 > spec.dead_storage_m3
                and not (seepage_hold and regime == "maha_cyclone" and spec.tier == "minor_dad")
            )

            wet_transfer_pct = int(round(min(0.65, max(0.35, spec.return_flow_frac * 3.0)) * 100))
            ret_pct = int(round(spec.return_flow_frac * 100))

            contexts[tid] = _TankPhysicsContext(
                spec=spec,
                state=state,
                initial_storage_m3=int(round(state.storage_m3)),
                capacity_m3=int(round(spec.capacity_m3)),
                dead_storage_m3=int(math.ceil(spec.dead_storage_m3)),
                local_inflow_24h_m3=int(round(local_inflow)),
                evap_loss_24h_m3=int(round(evap_loss)),
                max_sluice_vol_24h_m3=int(round(max_sluice_vol)),
                unit_notch_vol_m3=unit_vol,
                local_area_m2=local_area,
                max_drawdown_vol_m3=max_dd_vol,
                effective_max_drawdown_m=eff_max_dd,
                initial_fb_mm=int(round(state.freeboard_m * 1000.0)),
                surcharge_pct=int(round(s_frac * 100)),
                wet_sluice_transfer_pct=wet_transfer_pct,
                return_flow_pct=ret_pct,
                ponrajah_cyclone_infeasible=ponrajah_infeasible,
                seepage_hold_active=seepage_hold,
                pre_release_feasible=can_physically_release,
                inflow_to_sluice_ratio=inflow_ratio,
                bid=latest_bids.get(tid),
            )

        return contexts

    def _solve_core(
        self,
        order: list[TankId],
        upstreams: Mapping[TankId, list[TankId]],
        downstream: Mapping[TankId, TankId | None],
        contexts: Mapping[TankId, _TankPhysicsContext],
        regime: RegimeMode,
        forced_notch: tuple[TankId, int] | None = None,
        relaxed_diagnostic: bool = False,
        time_limit_override_s: float | None = None,
    ) -> _CoreSolveOutput:
        """Build and solve the exact OR-Tools CP-SAT model for the cascade."""
        t0 = time.perf_counter()
        model = cp_model.CpModel()

        max_possible_vol = (
            sum(
                ctx.initial_storage_m3 + ctx.local_inflow_24h_m3 + ctx.capacity_m3 + ctx.max_sluice_vol_24h_m3
                for ctx in contexts.values()
            )
            + 10_000_000
        )

        notch_vars: dict[TankId, cp_model.IntVar] = {}
        is_releasing_vars: dict[TankId, cp_model.IntVar] = {}
        sluice_vol_vars: dict[TankId, cp_model.IntVar] = {}
        end_storage_vars: dict[TankId, cp_model.IntVar] = {}
        spill_vol_vars: dict[TankId, cp_model.IntVar] = {}
        excess_vars: dict[TankId, cp_model.IntVar] = {}
        proj_fb_mm_vars: dict[TankId, cp_model.IntVar] = {}

        # Diagnostic slack variables (pinned to 0 in strict mode; relaxed in counterfactual diagnosis)
        slack_dead_vars: dict[TankId, cp_model.IntVar] = {}
        slack_dd_vars: dict[TankId, cp_model.IntVar] = {}
        slack_fb_vars: dict[TankId, cp_model.IntVar] = {}
        slack_ponrajah_vars: dict[TankId, cp_model.IntVar] = {}
        slack_seepage_vars: dict[TankId, cp_model.IntVar] = {}

        # Yala Bethma + OFC decision variables
        bethma_pct_vars: dict[TankId, cp_model.IntVar] = {}
        paddy_d10_vars: dict[TankId, cp_model.IntVar] = {}
        ofc_d10_vars: dict[TankId, cp_model.IntVar] = {}
        gross_crop_vol_vars: dict[TankId, cp_model.IntVar] = {}
        cascade_transfer_vars: dict[TankId, cp_model.IntVar] = {}

        link_inflow: dict[tuple[TankId, TankId], cp_model.LinearExpr] = {}
        m3_per_mm_by_tank: dict[TankId, int] = {}

        # 1. Create per-tank variables and mass-balance + physical invariants
        for tid in order:
            ctx = contexts[tid]
            spec = ctx.spec

            n_var = model.NewIntVar(0, spec.sluice_notches, f"notch_{tid}")
            notch_vars[tid] = n_var

            if forced_notch is not None and forced_notch[0] == tid:
                model.Add(n_var == forced_notch[1])

            rel_bool = model.NewBoolVar(f"releasing_{tid}")
            is_releasing_vars[tid] = rel_bool
            model.Add(n_var >= 1).OnlyEnforceIf(rel_bool)
            model.Add(n_var == 0).OnlyEnforceIf(rel_bool.Not())

            sv_var = model.NewIntVar(0, spec.sluice_notches * ctx.unit_notch_vol_m3, f"sluice_vol_{tid}")
            model.Add(sv_var == n_var * ctx.unit_notch_vol_m3)
            sluice_vol_vars[tid] = sv_var

            # Slacks: 0 in strict mode, open in relaxed counterfactual diagnostic mode
            if relaxed_diagnostic:
                s_dead = model.NewIntVar(0, max_possible_vol, f"slack_dead_{tid}")
                s_dd = model.NewIntVar(0, max_possible_vol, f"slack_dd_{tid}")
                s_fb = model.NewIntVar(0, 10_000, f"slack_fb_{tid}")
                s_pon = model.NewIntVar(0, 1, f"slack_pon_{tid}")
                s_seep = model.NewIntVar(0, 1, f"slack_seep_{tid}")
            else:
                s_dead = model.NewConstant(0)
                s_dd = model.NewConstant(0)
                s_fb = model.NewConstant(0)
                s_pon = model.NewConstant(0)
                s_seep = model.NewConstant(0)
            slack_dead_vars[tid] = s_dead
            slack_dd_vars[tid] = s_dd
            slack_fb_vars[tid] = s_fb
            slack_ponrajah_vars[tid] = s_pon
            slack_seepage_vars[tid] = s_seep

            # Invariant 2: Ponrajah cyclone futility & severe seepage hold on minor DAD tanks
            if ctx.ponrajah_cyclone_infeasible:
                if ctx.seepage_hold_active:
                    if relaxed_diagnostic:
                        b_seep_zero = model.NewBoolVar(f"seep_zero_{tid}")
                        model.Add(s_seep == 0).OnlyEnforceIf(b_seep_zero)
                        model.Add(s_seep == 1).OnlyEnforceIf(b_seep_zero.Not())
                        model.Add(n_var == 0).OnlyEnforceIf(b_seep_zero)
                    else:
                        model.Add(n_var == 0)
                else:
                    if relaxed_diagnostic:
                        b_pon_zero = model.NewBoolVar(f"pon_zero_{tid}")
                        model.Add(s_pon == 0).OnlyEnforceIf(b_pon_zero)
                        model.Add(s_pon == 1).OnlyEnforceIf(b_pon_zero.Not())
                        model.Add(n_var == 0).OnlyEnforceIf(b_pon_zero)
                    else:
                        model.Add(n_var == 0)
            elif ctx.seepage_hold_active and regime == "maha_cyclone" and spec.tier == "minor_dad":
                if relaxed_diagnostic:
                    b_seep_zero = model.NewBoolVar(f"seep_zero_{tid}")
                    model.Add(s_seep == 0).OnlyEnforceIf(b_seep_zero)
                    model.Add(s_seep == 1).OnlyEnforceIf(b_seep_zero.Not())
                    model.Add(n_var == 0).OnlyEnforceIf(b_seep_zero)
                else:
                    model.Add(n_var == 0)

            # Upstream inflow over 24h (spill + sluice drainage/return transfer)
            up_inflow_terms: list[cp_model.LinearExpr] = []
            m3_per_mm_by_tank[tid] = max(1, int(round(ctx.local_area_m2 / 1000.0)))
            for uid in upstreams[tid]:
                u_ctx = contexts[uid]
                # 85% of upstream spillway overflow reaches downstream tank in 24h
                up_spill_term = model.NewIntVar(0, max_possible_vol, f"up_spill_{uid}_to_{tid}")
                model.AddDivisionEquality(up_spill_term, spill_vol_vars[uid] * 85, 100)
                up_inflow_terms.append(up_spill_term)

                # Upstream sluice release reaching downstream channel
                transfer_pct = (
                    u_ctx.wet_sluice_transfer_pct
                    if regime in ("maha_cyclone", "maha_moderate")
                    else u_ctx.return_flow_pct
                )
                up_sluice_term = model.NewIntVar(0, max_possible_vol, f"up_sluice_{uid}_to_{tid}")
                model.AddDivisionEquality(up_sluice_term, sluice_vol_vars[uid] * transfer_pct, 100)
                up_inflow_terms.append(up_sluice_term)
                link_inflow[(uid, tid)] = up_spill_term + up_sluice_term

            raw_storage = model.NewIntVar(-max_possible_vol, max_possible_vol, f"raw_storage_{tid}")
            model.Add(
                raw_storage
                == ctx.initial_storage_m3
                + ctx.local_inflow_24h_m3
                + sum(up_inflow_terms)
                - sv_var
                - ctx.evap_loss_24h_m3
            )

            # Excess volume above FSL partitions into spillway discharge and peak surcharge
            ex_var = model.NewIntVar(0, max_possible_vol, f"excess_{tid}")
            diff_above_cap = model.NewIntVar(-max_possible_vol, max_possible_vol, f"diff_cap_{tid}")
            model.Add(diff_above_cap == raw_storage - ctx.capacity_m3)
            model.AddMaxEquality(ex_var, [model.NewConstant(0), diff_above_cap])
            excess_vars[tid] = ex_var

            spill_pct = 100 - ctx.surcharge_pct
            sp_var = model.NewIntVar(0, max_possible_vol, f"spill_{tid}")
            model.AddDivisionEquality(sp_var, ex_var * spill_pct, 100)
            spill_vol_vars[tid] = sp_var

            end_st = model.NewIntVar(-max_possible_vol, max_possible_vol, f"end_storage_{tid}")
            model.Add(end_st == raw_storage - sp_var)
            end_storage_vars[tid] = end_st

            # Invariant 3: Hard Kattakaduwa ecological dead-storage floor
            # If a tank already starts below dead storage, forbid any withdrawal (notch == 0).
            if ctx.initial_storage_m3 <= ctx.dead_storage_m3:
                min_floor = min(
                    ctx.dead_storage_m3,
                    max(0, ctx.initial_storage_m3 + ctx.local_inflow_24h_m3 - ctx.evap_loss_24h_m3),
                )
                model.Add(end_st + s_dead >= min_floor)
                if not relaxed_diagnostic:
                    model.Add(n_var == 0)
                else:
                    # Any forced withdrawal below dead storage creates exact dead-storage slack
                    model.Add(s_dead >= sv_var)
            else:
                model.Add(end_st + s_dead >= ctx.dead_storage_m3)

            # Invariant 4: Max safe drawdown rate (prevents rapid-drawdown slope slump)
            # Check both net 24h drawdown and pre-storm drawdown margin
            model.Add(ctx.initial_storage_m3 - end_st <= ctx.max_drawdown_vol_m3 + s_dd)
            # Also ensure sluice volume alone cannot outstrip safe drawdown before peak inflow arrives
            pre_storm_inflow_credit = ctx.local_inflow_24h_m3 // 2
            model.Add(sv_var - pre_storm_inflow_credit <= ctx.max_drawdown_vol_m3 + s_dd)

            # Linearized stage change (mm) and projected freeboard (mm)
            m3_per_mm = max(1, int(round(ctx.local_area_m2 / 1000.0)))
            delta_vol = model.NewIntVar(-max_possible_vol, max_possible_vol, f"dvol_{tid}")
            model.Add(delta_vol == end_st - ctx.initial_storage_m3)
            delta_h_mm = model.NewIntVar(-20_000, 20_000, f"dh_mm_{tid}")
            # Signed integer division in CP-SAT: use linear inequality envelope for exact rounding
            model.Add(delta_h_mm * m3_per_mm <= delta_vol + m3_per_mm - 1)
            model.Add(delta_h_mm * m3_per_mm >= delta_vol - m3_per_mm + 1)

            fb_mm = model.NewIntVar(-10_000, 20_000, f"proj_fb_mm_{tid}")
            model.Add(fb_mm == ctx.initial_fb_mm - delta_h_mm)
            proj_fb_mm_vars[tid] = fb_mm

        # 2. Invariant 5: Downstream channel safety coupling (never leave a downstream tank worse off).
        # If the downstream tank keeps 0.50 m of freeboard with every gate shut, a release may not push it
        # below 0.50 m. If the storm alone takes it below 0.50 m, a release must be offset by the spill it
        # saves, so the downstream tank receives no extra water in the 24 h window (a cyclone pre-release
        # mostly turns spill into earlier sluice flow). Slack (diagnostic mode only) is in mm of stage.
        no_release_fb, no_release_spill = _no_release_projection(order, contexts, upstreams)
        fb_penalty_terms: list[cp_model.LinearExpr] = []
        for tid in order:
            d_tid = downstream[tid]
            if d_tid is None:
                continue
            rel_bool = is_releasing_vars[tid]
            if no_release_fb[d_tid] >= CRITICAL_FREEBOARD_MM or (tid, d_tid) not in link_inflow:
                model.Add(
                    proj_fb_mm_vars[d_tid] + slack_fb_vars[d_tid] >= CRITICAL_FREEBOARD_MM
                ).OnlyEnforceIf(rel_bool)
            else:
                inflow_without = int(0.85 * no_release_spill[tid]) + COUPLING_TOLERANCE_M3
                model.Add(
                    link_inflow[(tid, d_tid)]
                    <= inflow_without + slack_fb_vars[d_tid] * m3_per_mm_by_tank[d_tid]
                ).OnlyEnforceIf(rel_bool)
            # Soft penalty for eroding the downstream margin below 0.75 m (relative to doing nothing)
            margin_def = model.NewIntVar(0, 10_000, f"fb_margin_def_{tid}_{d_tid}")
            soft_floor = min(750, no_release_fb[d_tid])
            model.Add(margin_def >= soft_floor - proj_fb_mm_vars[d_tid]).OnlyEnforceIf(rel_bool)
            fb_penalty_terms.append(margin_def)

        # 3. Regime-specific objectives & Yala Bethma/OFC sub-model
        objective_terms: list[cp_model.LinearExpr] = []

        if relaxed_diagnostic:
            # Diagnostic counterfactual solve: find minimum-violation physical consequence
            for tid in order:
                objective_terms.append(-1_000_000 * slack_dead_vars[tid])
                objective_terms.append(-2_000_000 * slack_fb_vars[tid])
                objective_terms.append(-500_000 * slack_dd_vars[tid])
                objective_terms.append(-10_000_000 * slack_ponrajah_vars[tid])
                objective_terms.append(-10_000_000 * slack_seepage_vars[tid])
                # Secondary tie-breaker: keep non-forced tanks near safe nominal behavior
                if forced_notch is None or forced_notch[0] != tid:
                    objective_terms.append(-100 * excess_vars[tid])
        elif regime in ("maha_cyclone", "maha_moderate"):
            flood_pool_frac = 0.80 if regime == "maha_cyclone" else 0.88
            for tid in order:
                ctx = contexts[tid]
                spec = ctx.spec
                bid = ctx.bid

                # Heavy penalty on flood spill / excess above FSL scaled by risk & households
                risk_weight = int(
                    round(
                        (1.0 + ctx.state.bund_fragility_rho * 3.0)
                        * (1.0 + spec.downstream_households / 100.0)
                        * 100
                    )
                )
                objective_terms.append(-risk_weight * excess_vars[tid])

                # Reward building safe anticipatory buffer down to flood-control pool target
                flood_target_m3 = int(round(ctx.capacity_m3 * flood_pool_frac))
                above_flood_pool = model.NewIntVar(0, max_possible_vol, f"above_fpool_{tid}")
                diff_fp = model.NewIntVar(-max_possible_vol, max_possible_vol, f"diff_fp_{tid}")
                model.Add(diff_fp == end_storage_vars[tid] - flood_target_m3)
                model.AddMaxEquality(above_flood_pool, [model.NewConstant(0), diff_fp])
                buffer_weight = 45 if regime == "maha_cyclone" else 22
                objective_terms.append(-buffer_weight * above_flood_pool)

                # Explicit bonus for gated collector pre-release during cyclone surge
                if regime == "maha_cyclone" and ctx.pre_release_feasible:
                    objective_terms.append(35 * sluice_vol_vars[tid])

                # Incorporate VERDANT Govi Samithiya bids (marginal water value & soft floor)
                mwv_lkr = bid.marginal_water_value_lkr_m3 if bid is not None else 12.0
                mwv_weight = max(1, int(round(mwv_lkr * 0.6)))
                # Penalize releasing water below the flood-control pool (conserves valuable water!)
                below_flood_pool_drop = model.NewIntVar(0, max_possible_vol, f"below_fp_{tid}")
                diff_below_fp = model.NewIntVar(-max_possible_vol, max_possible_vol, f"diff_bfp_{tid}")
                model.Add(diff_below_fp == flood_target_m3 - end_storage_vars[tid])
                model.AddMaxEquality(below_flood_pool_drop, [model.NewConstant(0), diff_below_fp])
                objective_terms.append(-mwv_weight * below_flood_pool_drop)

                if bid is not None:
                    # Soft preference for stakeholder min_safe_storage_m3 (never overrides hard dead floor)
                    bid_floor = max(ctx.dead_storage_m3, int(round(bid.min_safe_storage_m3)))
                    bid_shortfall = model.NewIntVar(0, max_possible_vol, f"bid_shortfall_{tid}")
                    diff_bid = model.NewIntVar(-max_possible_vol, max_possible_vol, f"diff_bid_{tid}")
                    model.Add(diff_bid == bid_floor - end_storage_vars[tid])
                    model.AddMaxEquality(bid_shortfall, [model.NewConstant(0), diff_bid])
                    veto_mult = 3 if bid.veto_flag else 1
                    objective_terms.append(-mwv_weight * veto_mult * bid_shortfall)

                    # Voluntary pre-release offer cooperation bonus when tank is above flood pool
                    above_fp_inflow = ctx.initial_storage_m3 + ctx.local_inflow_24h_m3 > flood_target_m3
                    if bid.pre_release_offer_m3 > 0 and above_fp_inflow:
                        offer_cap = int(round(bid.pre_release_offer_m3))
                        honored_offer = model.NewIntVar(0, offer_cap, f"offer_honored_{tid}")
                        model.AddMinEquality(
                            honored_offer,
                            [sluice_vol_vars[tid], model.NewConstant(offer_cap)],
                        )
                        objective_terms.append(12 * honored_offer)

            # Downstream channel freeboard safety coupling penalty
            for margin_def in fb_penalty_terms:
                objective_terms.append(-25_000 * margin_def)
        else:
            # YALA DROUGHT REGIME: Joint Bethma consolidation + OFC switching + Cascade Equity
            for tid in order:
                ctx = contexts[tid]
                spec = ctx.spec
                cmd_d10 = max(1, int(round(spec.command_ha * 10.0)))

                usable_m3 = max(0, ctx.initial_storage_m3 + ctx.local_inflow_24h_m3 - ctx.dead_storage_m3)
                # Max seasonal cascade transfer this tank can share downstream (if it has a downstream tank)
                has_down = downstream[tid] is not None
                max_transfer_m3 = (
                    min(usable_m3, int(round(ctx.max_sluice_vol_24h_m3 * YALA_TRANSFER_DAYS)))
                    if has_down
                    else 0
                )
                tr_var = model.NewIntVar(0, max_transfer_m3, f"yala_transfer_{tid}")
                cascade_transfer_vars[tid] = tr_var

                # Seasonal return flow + coordinated cascade sharing arriving from upstream tanks
                seasonal_in_terms: list[cp_model.LinearExpr] = []
                for uid in upstreams[tid]:
                    u_ctx = contexts[uid]
                    # Upstream irrigation return flow (IWMI RR-48 cascade reuse!)
                    u_ret = model.NewIntVar(0, max_possible_vol, f"yala_ret_{uid}_to_{tid}")
                    model.AddDivisionEquality(u_ret, gross_crop_vol_vars[uid] * u_ctx.return_flow_pct, 100)
                    seasonal_in_terms.append(u_ret)
                    # Coordinated head-to-tail canal sharing at 62% consolidated conveyance efficiency
                    u_tr_in = model.NewIntVar(0, max_possible_vol, f"yala_tr_in_{uid}_to_{tid}")
                    model.AddDivisionEquality(u_tr_in, cascade_transfer_vars[uid] * 62, 100)
                    seasonal_in_terms.append(u_tr_in)

                paddy_d10 = model.NewIntVar(0, cmd_d10, f"paddy_d10_{tid}")
                ofc_d10 = model.NewIntVar(0, cmd_d10, f"ofc_d10_{tid}")
                paddy_d10_vars[tid] = paddy_d10
                ofc_d10_vars[tid] = ofc_d10

                cult_d10 = model.NewIntVar(0, cmd_d10, f"cult_d10_{tid}")
                model.Add(cult_d10 == paddy_d10 + ofc_d10)

                # Determine minimum feasible Bethma percentage (25% if water exists, 0% if at dead storage)
                min_ofc_25_vol = int(math.ceil((0.25 * spec.command_ha + 0.1) * OFC_GROSS_CONSOL_M3_PER_HA))
                can_support_25 = usable_m3 >= min_ofc_25_vol or len(upstreams[tid]) > 0
                lb_bethma = 25 if (usable_m3 >= min_ofc_25_vol) else 0
                # If tank relies on upstream return flow, let CP-SAT choose >=25 if reachable, else >=0
                b_pct = model.NewIntVar(lb_bethma, 100, f"bethma_pct_{tid}")
                bethma_pct_vars[tid] = b_pct

                # Link bethma_pct == round(100 * cult_d10 / cmd_d10)
                model.Add(b_pct * cmd_d10 - 50 <= cult_d10 * 100)
                model.Add(cult_d10 * 100 <= b_pct * cmd_d10 + 50)

                # Gross consolidated seasonal water required (m^3)
                g_vol = model.NewIntVar(0, max_possible_vol, f"gross_crop_vol_{tid}")
                model.Add(
                    g_vol * 10
                    >= paddy_d10 * PADDY_GROSS_CONSOL_M3_PER_HA + ofc_d10 * OFC_GROSS_CONSOL_M3_PER_HA
                )
                model.Add(
                    g_vol * 10
                    <= paddy_d10 * PADDY_GROSS_CONSOL_M3_PER_HA + ofc_d10 * OFC_GROSS_CONSOL_M3_PER_HA + 9
                )
                gross_crop_vol_vars[tid] = g_vol

                # Hard seasonal water budget respecting Kattakaduwa dead storage
                model.Add(g_vol + tr_var <= usable_m3 + sum(seasonal_in_terms))

                # Link today's discrete sorowwa sluice notch to daily Bethma irrigation + transfer issue
                daily_issue_m3 = model.NewIntVar(0, max_possible_vol, f"daily_issue_{tid}")
                daily_crop = model.NewIntVar(0, max_possible_vol, f"daily_crop_{tid}")
                daily_tr = model.NewIntVar(0, max_possible_vol, f"daily_tr_{tid}")
                model.AddDivisionEquality(daily_crop, g_vol, int(YALA_IRRIGATION_DAYS))
                model.AddDivisionEquality(daily_tr, tr_var, int(YALA_TRANSFER_DAYS))
                model.Add(daily_issue_m3 == daily_crop + daily_tr)

                # Penalize deviation between discrete 24h sluice volume and target daily issue
                issue_dev = model.NewIntVar(0, max_possible_vol, f"issue_dev_{tid}")
                model.Add(issue_dev >= sluice_vol_vars[tid] - daily_issue_m3)
                model.Add(issue_dev >= daily_issue_m3 - sluice_vol_vars[tid])
                objective_terms.append(-20 * issue_dev)

                # Prefer keeping a modest buffer above dead storage & reward high-value bid crops
                bid = ctx.bid
                bid_mult = max(1, int(round((bid.marginal_water_value_lkr_m3 if bid else 20.0) / 10.0)))
                # Reward cultivated Bethma fraction (total farm family participation)
                objective_terms.append(8_000 * bid_mult * b_pct)
                # Gentle reward for staple paddy once equity is served (OFC still wins under scarcity!)
                objective_terms.append(450 * paddy_d10)
                # Reward OFC adoption explicitly for drought resilience
                objective_terms.append(350 * ofc_d10)
                # Encourage >= 25% Bethma on return-flow-dependent tanks whenever feasible
                if can_support_25 and lb_bethma == 0:
                    meets_25 = model.NewBoolVar(f"meets_25_{tid}")
                    model.Add(b_pct >= 25).OnlyEnforceIf(meets_25)
                    model.Add(b_pct < 25).OnlyEnforceIf(meets_25.Not())
                    objective_terms.append(250_000 * meets_25)
                # Small penalty on unnecessary cascade transfer so water is only transferred to help equity
                objective_terms.append(-1 * tr_var)

            # Cascade-wide equity objective: Rawlsian maximin + spread minimization (drives Gini down!)
            if bethma_pct_vars:
                all_b = list(bethma_pct_vars.values())
                min_b = model.NewIntVar(0, 100, "min_bethma_pct")
                max_b = model.NewIntVar(0, 100, "max_bethma_pct")
                model.AddMinEquality(min_b, all_b)
                model.AddMaxEquality(max_b, all_b)
                spread_b = model.NewIntVar(0, 100, "spread_bethma_pct")
                model.Add(spread_b == max_b - min_b)

                # Strongly lift the worst-off tail-end tank and compress head-tail inequity!
                objective_terms.append(200_000 * min_b)
                objective_terms.append(-120_000 * spread_b)

                # L1 deviation from the cascade mean (O(N) variables; tracks the Gini numerator closely
                # and scales to basins with hundreds of tanks, unlike pairwise gaps)
                n_b = len(all_b)
                sum_b = model.NewIntVar(0, 100 * n_b, "sum_bethma_pct")
                model.Add(sum_b == sum(all_b))
                for k, (b_tid, b_var) in enumerate(bethma_pct_vars.items()):
                    dev = model.NewIntVar(0, 100 * n_b, f"dev_{k}_{b_tid}")
                    model.Add(dev >= n_b * b_var - sum_b)
                    model.Add(dev >= sum_b - n_b * b_var)
                    objective_terms.append(-(18_000 * max(1, n_b - 1) // n_b) * dev)

            for margin_def in fb_penalty_terms:
                objective_terms.append(-25_000 * margin_def)

        model.Maximize(sum(objective_terms))

        solver = cp_model.CpSolver()
        limit_s = time_limit_override_s if time_limit_override_s is not None else self.time_limit_s
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = 42
        # Deterministic work budget: the same inputs give the same plan on every run (reproducible demo
        # numbers); the wall-clock limit is only a safety net.
        solver.parameters.max_deterministic_time = limit_s
        solver.parameters.max_time_in_seconds = limit_s * 4

        status = solver.Solve(model)
        solve_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        if status == cp_model.OPTIMAL:
            status_name = "OPTIMAL"
        elif status == cp_model.FEASIBLE:
            status_name = "FEASIBLE"
        else:
            status_name = "INFEASIBLE"

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return _CoreSolveOutput(
                status_name=status_name,
                solve_ms=solve_ms,
                notches={},
                sluice_vols_m3={},
                end_storages_m3={},
                spill_vols_m3={},
                proj_fb_mm={},
                proj_level_m={},
                bethma_pct={},
                paddy_ha_d10={},
                ofc_ha_d10={},
                cascade_transfers_m3={},
                slack_dead_storage_m3={},
                slack_drawdown_m3={},
                slack_downstream_fb_mm={},
                slack_ponrajah={},
                slack_seepage={},
            )

        notches: dict[TankId, int] = {}
        sluice_vols: dict[TankId, int] = {}
        end_storages: dict[TankId, int] = {}
        spill_vols: dict[TankId, int] = {}
        proj_fb_mm: dict[TankId, int] = {}
        proj_level_m: dict[TankId, float] = {}
        bethma_out: dict[TankId, int] = {}
        paddy_out: dict[TankId, int] = {}
        ofc_out: dict[TankId, int] = {}
        transfers_out: dict[TankId, int] = {}
        s_dead_out: dict[TankId, int] = {}
        s_dd_out: dict[TankId, int] = {}
        s_fb_out: dict[TankId, int] = {}
        s_pon_out: dict[TankId, int] = {}
        s_seep_out: dict[TankId, int] = {}

        for tid in order:
            ctx = contexts[tid]
            notches[tid] = int(solver.Value(notch_vars[tid]))
            sluice_vols[tid] = int(solver.Value(sluice_vol_vars[tid]))
            end_st_val = int(solver.Value(end_storage_vars[tid]))
            end_storages[tid] = end_st_val
            spill_vols[tid] = int(solver.Value(spill_vol_vars[tid]))
            proj_fb_mm[tid] = int(solver.Value(proj_fb_mm_vars[tid]))

            delta_h_exact_m = (end_st_val - ctx.initial_storage_m3) / ctx.local_area_m2
            proj_level_m[tid] = round(max(0.0, ctx.state.water_level_m + delta_h_exact_m), 4)

            if tid in bethma_pct_vars:
                bethma_out[tid] = int(solver.Value(bethma_pct_vars[tid]))
                paddy_out[tid] = int(solver.Value(paddy_d10_vars[tid]))
                ofc_out[tid] = int(solver.Value(ofc_d10_vars[tid]))
                transfers_out[tid] = int(solver.Value(cascade_transfer_vars[tid]))
            else:
                bethma_out[tid] = 100
                paddy_out[tid] = int(round(ctx.spec.command_ha * 10.0))
                ofc_out[tid] = 0
                transfers_out[tid] = 0

            s_dead_out[tid] = int(solver.Value(slack_dead_vars[tid]))
            s_dd_out[tid] = int(solver.Value(slack_dd_vars[tid]))
            s_fb_out[tid] = int(solver.Value(slack_fb_vars[tid]))
            s_pon_out[tid] = int(solver.Value(slack_ponrajah_vars[tid]))
            s_seep_out[tid] = int(solver.Value(slack_seepage_vars[tid]))

        return _CoreSolveOutput(
            status_name=status_name,
            solve_ms=solve_ms,
            notches=notches,
            sluice_vols_m3=sluice_vols,
            end_storages_m3=end_storages,
            spill_vols_m3=spill_vols,
            proj_fb_mm=proj_fb_mm,
            proj_level_m=proj_level_m,
            bethma_pct=bethma_out,
            paddy_ha_d10=paddy_out,
            ofc_ha_d10=ofc_out,
            cascade_transfers_m3=transfers_out,
            slack_dead_storage_m3=s_dead_out,
            slack_drawdown_m3=s_dd_out,
            slack_downstream_fb_mm=s_fb_out,
            slack_ponrajah=s_pon_out,
            slack_seepage=s_seep_out,
        )

    def optimize_crew_dispatch(
        self,
        specs: Sequence[TankStaticSpec] | Mapping[TankId, TankStaticSpec],
        states: Sequence[TankDynamicState] | Mapping[TankId, TankDynamicState],
        regime: RegimeMode = "maha_cyclone",
        available_crews: int = 2,
    ) -> list[CrewDispatchAssignment]:
        """Combinatorial OR-Tools CP-SAT router for bund-inspection & sandbag crews."""
        if available_crews <= 0:
            return []

        specs_map = _normalize_specs(specs)
        states_map = _normalize_states(states)
        tank_ids = [tid for tid in specs_map if tid in states_map]
        if not tank_ids:
            return []

        # In Yala drought, only dispatch crews if structural fragility or degraded sensors warrant action
        if regime == "yala_drought":
            candidate_ids = [
                tid
                for tid in tank_ids
                if states_map[tid].bund_fragility_rho >= 0.35
                or states_map[tid].seepage_severity in ("elevated", "critical")
                or states_map[tid].degraded_mode
                or states_map[tid].trust_score < 0.70
            ]
            if not candidate_ids:
                return []
        else:
            candidate_ids = tank_ids

        num_crews = min(available_crews, len(candidate_ids))

        # Road speed and mobilization delay reflect Sri Lankan rural bund tracks under regime weather
        if regime == "maha_cyclone":
            road_speed_kmh = 22.0
            mobilization_min = 8
        elif regime == "maha_moderate":
            road_speed_kmh = 30.0
            mobilization_min = 6
        else:
            road_speed_kmh = 38.0
            mobilization_min = 5
        road_circuity = 1.35

        # Crews mobilise from the cascade's centre (Agrarian Services Centre proxy) with small offsets;
        # the original Thirappane roster is kept when optimising the legacy 6-tank study cascade.
        cen_lat = sum(specs_map[t].lat for t in candidate_ids) / len(candidate_ids)
        cen_lon = sum(specs_map[t].lon for t in candidate_ids) / len(candidate_ids)
        legacy = all(
            abs(specs_map[t].lat - 8.22) < 0.05 and abs(specs_map[t].lon - 80.525) < 0.05
            for t in candidate_ids
        )
        offsets = (
            (0.0, 0.0),
            (0.012, -0.010),
            (-0.012, 0.010),
            (0.010, 0.012),
            (-0.010, -0.012),
            (0.0, 0.015),
        )
        crews: list[tuple[str, float, float]] = []
        for idx in range(num_crews):
            if legacy and idx < len(_CREW_ROSTER):
                crews.append(_CREW_ROSTER[idx])
            else:
                dlat, dlon = offsets[idx % len(offsets)]
                crews.append((_CREW_ROSTER[idx % len(_CREW_ROSTER)][0], cen_lat + dlat, cen_lon + dlon))

        risk_scores: dict[TankId, float] = {}
        is_piping: dict[TankId, bool] = {}
        task_types: dict[TankId, str] = {}
        for tid in candidate_ids:
            spec = specs_map[tid]
            st = states_map[tid]
            risk_scores[tid] = round(
                st.bund_fragility_rho * spec.downstream_households * (1.0 + st.fill_pct / 100.0),
                2,
            )
            piping_flag = st.bund_fragility_rho >= SEEPAGE_HOLD_RHO_THRESHOLD or st.seepage_severity in (
                "elevated",
                "critical",
            )
            is_piping[tid] = piping_flag
            if piping_flag:
                task_types[tid] = "sandbag_piping"
            elif (
                regime == "maha_cyclone"
                or st.outflow_spill_m3s > 0.0
                or st.fill_pct >= 90.0
                or st.freeboard_m < 0.65
            ):
                task_types[tid] = "spillway_debris_clear"
            elif st.degraded_mode or st.trust_score < 0.70:
                task_types[tid] = "gauge_verify"
            else:
                task_types[tid] = "sluice_inspection"

        eta_matrix: dict[tuple[int, TankId], int] = {}
        for c_idx, (_, c_lat, c_lon) in enumerate(crews):
            for tid in candidate_ids:
                spec = specs_map[tid]
                dist_km = _haversine_km(c_lat, c_lon, spec.lat, spec.lon) * road_circuity
                travel_min = (dist_km / road_speed_kmh) * 60.0
                eta_matrix[(c_idx, tid)] = max(5, int(round(mobilization_min + travel_min)))

        # CP-SAT weighted bipartite assignment maximizing risk coverage while minimizing ETA
        model = cp_model.CpModel()
        x: dict[tuple[int, TankId], cp_model.IntVar] = {}
        for c_idx in range(num_crews):
            for tid in candidate_ids:
                x[(c_idx, tid)] = model.NewBoolVar(f"crew_{c_idx}_{tid}")

        # Each crew serves exactly one priority tank; each tank gets at most one primary crew
        for c_idx in range(num_crews):
            model.Add(sum(x[(c_idx, tid)] for tid in candidate_ids) == 1)
        for tid in candidate_ids:
            model.Add(sum(x[(c_idx, tid)] for c_idx in range(num_crews)) <= 1)

        obj_terms: list[cp_model.LinearExpr] = []
        for c_idx in range(num_crews):
            for tid in candidate_ids:
                risk_int = int(round(risk_scores[tid] * 100.0))
                piping_tier = 100_000_000 if is_piping[tid] else 0
                eta_m = eta_matrix[(c_idx, tid)]
                # Weight ETA more heavily on higher-risk tanks so the closest crew hits #1 urgency
                eta_weight = 500 + (risk_int // 20) + (5_000 if is_piping[tid] else 0)
                score = piping_tier + risk_int * 10_000 - eta_m * eta_weight
                obj_terms.append(score * x[(c_idx, tid)])

        model.Maximize(sum(obj_terms))
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.max_time_in_seconds = 0.5
        solver.parameters.random_seed = 42
        status = solver.Solve(model)

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return []

        selected: list[tuple[bool, float, int, str, TankId]] = []
        for c_idx, (crew_id, _, _) in enumerate(crews):
            for tid in candidate_ids:
                if solver.Value(x[(c_idx, tid)]) == 1:
                    selected.append(
                        (
                            is_piping[tid],
                            risk_scores[tid],
                            eta_matrix[(c_idx, tid)],
                            crew_id,
                            tid,
                        )
                    )

        # Rank dispatches deterministically: active piping first, then descending risk score, then fastest ETA
        selected.sort(key=lambda item: (not item[0], -item[1], item[2], item[4]))

        assignments: list[CrewDispatchAssignment] = []
        for rank, (_, r_score, eta_min, crew_id, tid) in enumerate(selected, start=1):
            assignments.append(
                CrewDispatchAssignment(
                    crew_id=crew_id,
                    tank_id=tid,
                    priority_rank=rank,
                    eta_minutes=eta_min,
                    task_type=task_types[tid],  # type: ignore[arg-type]
                    risk_score=r_score,
                    households_protected=specs_map[tid].downstream_households,
                )
            )
        return assignments

    def _compute_warning_lead_time_hours(
        self,
        order: list[TankId],
        upstreams: Mapping[TankId, list[TankId]],
        contexts: Mapping[TankId, _TankPhysicsContext],
        core: _CoreSolveOutput,
        regime: RegimeMode,
    ) -> float:
        """Compute minimum physical warning lead time (hours) across flood-threatened tanks."""
        if regime == "yala_drought":
            return 0.0

        lead_times: list[float] = []
        for tid in order:
            ctx = contexts[tid]
            up_spill_24h = sum(0.85 * core.spill_vols_m3.get(u, 0) for u in upstreams[tid])
            up_sluice_24h = sum(
                (contexts[u].wet_sluice_transfer_pct / 100.0) * core.sluice_vols_m3.get(u, 0)
                for u in upstreams[tid]
            )
            inflow_m3s = (ctx.local_inflow_24h_m3 + up_spill_24h + up_sluice_24h) / SECONDS_PER_DAY
            outflow_m3s = core.sluice_vols_m3.get(tid, 0) / SECONDS_PER_DAY
            net_m3s = inflow_m3s - outflow_m3s

            if net_m3s <= 1e-6:
                continue

            vol_to_fsl = ctx.capacity_m3 - ctx.initial_storage_m3
            if vol_to_fsl > 0:
                hours_to_fsl = vol_to_fsl / (net_m3s * 3_600.0)
                if hours_to_fsl <= 72.0:
                    lead_times.append(hours_to_fsl)
            else:
                # Already at/above FSL: compute lead time to critical 0.30 m freeboard surcharge
                remaining_safe_head_m = max(0.05, ctx.state.freeboard_m - 0.30)
                surcharge_vol_to_crit = remaining_safe_head_m * ctx.local_area_m2
                hours_to_crit = surcharge_vol_to_crit / (net_m3s * 3_600.0)
                lead_times.append(max(0.5, min(24.0, hours_to_crit)))

        if not lead_times:
            return 24.0 if regime == "maha_cyclone" else 0.0
        return round(min(lead_times), 2)

    def _compute_yala_metrics(
        self,
        order: list[TankId],
        upstreams: Mapping[TankId, list[TankId]],
        depth: Mapping[TankId, int],
        contexts: Mapping[TankId, _TankPhysicsContext],
        core: _CoreSolveOutput,
    ) -> tuple[float, float, float]:
        """Compute exact Yala water saved (m^3) and before/after Gini equity coefficients."""
        # Baseline: uncoordinated scattered paddy (~60% conveyance loss + head-end hoarding decay)
        service_before: list[float] = []
        service_after: list[float] = []
        total_uncoord_gross_for_same_area = 0.0
        total_coord_net_withdrawal = 0.0

        for tid in order:
            ctx = contexts[tid]
            spec = ctx.spec
            usable_m3 = max(
                0.0,
                float(ctx.initial_storage_m3 + ctx.local_inflow_24h_m3 - ctx.dead_storage_m3),
            )

            # Uncoordinated efficiency degrades head-to-tail (IWMI RR-48 head-end hoarding & late evap)
            eta_uncoord_i = max(0.20, (1.0 - UNCOORD_CONVEYANCE_LOSS) + 0.02 - 0.06 * depth[tid])
            paddy_req_m3 = spec.command_ha * PADDY_NET_IRRIGATION_M3_PER_HA
            cov_before = min(1.0, (usable_m3 * eta_uncoord_i) / paddy_req_m3)
            service_before.append(cov_before)

            b_frac = core.bethma_pct.get(tid, 0) / 100.0
            service_after.append(b_frac)

            paddy_ha = core.paddy_ha_d10.get(tid, 0) / 10.0
            ofc_ha = core.ofc_ha_d10.get(tid, 0) / 10.0
            cultivated_ha = paddy_ha + ofc_ha

            total_uncoord_gross_for_same_area += cultivated_ha * PADDY_GROSS_UNCOORD_M3_PER_HA
            gross_coord_i = paddy_ha * PADDY_GROSS_CONSOL_M3_PER_HA + ofc_ha * OFC_GROSS_CONSOL_M3_PER_HA
            # Upstream return flow reused inside cascade reduces net cascade extraction
            reused_return_i = sum(
                contexts[u].spec.return_flow_frac
                * (
                    (core.paddy_ha_d10.get(u, 0) / 10.0) * PADDY_GROSS_CONSOL_M3_PER_HA
                    + (core.ofc_ha_d10.get(u, 0) / 10.0) * OFC_GROSS_CONSOL_M3_PER_HA
                )
                for u in upstreams[tid]
            )
            total_coord_net_withdrawal += max(0.0, gross_coord_i - reused_return_i)

        water_saved = max(0.0, round(total_uncoord_gross_for_same_area - total_coord_net_withdrawal, 1))
        gini_before = compute_gini(service_before)
        gini_after = compute_gini(service_after)
        return water_saved, gini_before, gini_after

    def _build_action_plans(
        self,
        order: list[TankId],
        contexts: Mapping[TankId, _TankPhysicsContext],
        core: _CoreSolveOutput,
        regime: RegimeMode,
    ) -> list[SluiceActionPlan]:
        actions: list[SluiceActionPlan] = []
        for tid in order:
            ctx = contexts[tid]
            spec = ctx.spec
            rec_notch = core.notches.get(tid, 0)
            target_q = round((rec_notch / spec.sluice_notches) * spec.sluice_q_max_m3s, 4)
            bethma_frac = round(core.bethma_pct.get(tid, 100) / 100.0, 2) if regime == "yala_drought" else 1.0
            ofc_ha = round(core.ofc_ha_d10.get(tid, 0) / 10.0, 2) if regime == "yala_drought" else 0.0

            if regime == "yala_drought":
                if ctx.initial_storage_m3 <= ctx.dead_storage_m3 or (rec_notch == 0 and bethma_frac == 0.0):
                    mode = "conserve_dead_storage"
                    explanation = (
                        f"{spec.name_en}: Storage at Kattakaduwa dead-storage floor "
                        f"({ctx.dead_storage_m3:,} m³). Sluice held closed (notch 0/{spec.sluice_notches}) "
                        f"to protect wetland and domestic wells."
                    )
                else:
                    mode = "yala_bethma_allocation"
                    paddy_ha = round(core.paddy_ha_d10.get(tid, 0) / 10.0, 2)
                    tr_m3 = core.cascade_transfers_m3.get(tid, 0)
                    tr_note = f" + {tr_m3:,} m³ cascade equity transfer" if tr_m3 > 0 else ""
                    explanation = (
                        f"{spec.name_en}: Yala Bethma consolidation at {int(round(bethma_frac * 100))}% "
                        f"command ({paddy_ha:.1f} ha paddy + {ofc_ha:.1f} ha OFC mung bean/groundnut/sesame"
                        f"{tr_note}); daily sorowwa issue notch {rec_notch}/{spec.sluice_notches} "
                        f"({target_q:.3f} m³/s)."
                    )
            else:
                if ctx.ponrajah_cyclone_infeasible:
                    if ctx.seepage_hold_active:
                        mode = "seepage_relief_hold"
                        explanation = (
                            f"{spec.name_en}: Active bund seepage/piping "
                            f"(rho={ctx.state.bund_fragility_rho:.2f}) AND 24h cyclone inflow is "
                            f"{ctx.inflow_to_sluice_ratio:.1f}x max {spec.sluice_diameter_mm}mm "
                            f"sorowwa capacity ({spec.sluice_q_max_m3s:.3f} m³/s). Holding sluice "
                            f"closed to avoid conduit piping; sandbagging & spill warning required."
                        )
                    else:
                        mode = "spill_warning_only"
                        explanation = (
                            f"{spec.name_en}: Ponrajah sluice check FAILED for flood attenuation — "
                            f"24h storm inflow is {ctx.inflow_to_sluice_ratio:.1f}x max "
                            f"{spec.sluice_diameter_mm}mm sorowwa capacity "
                            f"({ctx.max_sluice_vol_24h_m3:,} m³/24h). Small pipe cannot stop "
                            f"cyclone; issuing downstream spill warning only."
                        )
                elif ctx.seepage_hold_active and rec_notch == 0:
                    mode = "seepage_relief_hold"
                    explanation = (
                        f"{spec.name_en}: Elevated bund fragility "
                        f"(rho={ctx.state.bund_fragility_rho:.2f}); holding sorowwa closed to "
                        f"prevent rapid-drawdown slope slump while inspection crew deploys."
                    )
                elif ctx.initial_storage_m3 <= ctx.dead_storage_m3:
                    mode = "conserve_dead_storage"
                    explanation = (
                        f"{spec.name_en}: Storage at Kattakaduwa ecological dead-storage floor "
                        f"({ctx.dead_storage_m3:,} m³); sorowwa kept closed."
                    )
                elif rec_notch > 0:
                    mode = "sluice_pre_release"
                    evac_m3 = core.sluice_vols_m3.get(tid, 0)
                    explanation = (
                        f"{spec.name_en}: Physically verified anticipatory pre-release at notch "
                        f"{rec_notch}/{spec.sluice_notches} ({target_q:.3f} m³/s, "
                        f"{evac_m3:,} m³/24h) within safe drawdown "
                        f"({ctx.effective_max_drawdown_m:.2f} m/day) and downstream freeboard guards."
                    )
                else:
                    mode = "spill_warning_only" if regime == "maha_cyclone" else "conserve_dead_storage"
                    if regime == "maha_moderate" and ctx.initial_storage_m3 > ctx.dead_storage_m3:
                        mode = "sluice_pre_release"
                        explanation = (
                            f"{spec.name_en}: Storage within safe flood-control buffer; holding "
                            f"sorowwa at notch 0/{spec.sluice_notches} to conserve water per "
                            f"Govi Samithiya marginal value."
                        )
                    else:
                        explanation = (
                            f"{spec.name_en}: Holding sorowwa at notch 0/{spec.sluice_notches} under hard "
                            f"physical and downstream safety constraints."
                        )

            actions.append(
                SluiceActionPlan(
                    tank_id=tid,
                    recommended_notch=rec_notch,
                    max_notches=spec.sluice_notches,
                    target_release_m3s=target_q,
                    physical_q_max_m3s=spec.sluice_q_max_m3s,
                    pre_release_feasible=ctx.pre_release_feasible,
                    advisory_mode=mode,  # type: ignore[arg-type]
                    yala_bethma_fraction=bethma_frac,
                    ofc_switch_ha=ofc_ha,
                    explanation_en=explanation,
                )
            )
        return actions

    def optimize_cascade(
        self,
        specs: Sequence[TankStaticSpec] | Mapping[TankId, TankStaticSpec],
        states: Sequence[TankDynamicState] | Mapping[TankId, TankDynamicState],
        forecast_rain_24h_mm: float,
        regime: RegimeMode,
        bids: Sequence[TankBidProposal] | None = None,
        available_crews: int = 2,
    ) -> CascadeOptimizationResult:
        """Run full deterministic OR-Tools CP-SAT optimization for the cascade."""
        specs_map = _normalize_specs(specs)
        states_map = _normalize_states(states)
        order, upstreams, downstream, depth = _topological_order(specs_map)
        contexts = self._build_physics_context(
            order, upstreams, specs_map, states_map, forecast_rain_24h_mm, regime, bids
        )

        core = self._solve_core(order, upstreams, downstream, contexts, regime)

        actions = self._build_action_plans(order, contexts, core, regime)
        crew_dispatches = self.optimize_crew_dispatch(
            specs_map, states_map, regime=regime, available_crews=available_crews
        )

        ecological_ok = all(
            core.end_storages_m3.get(tid, 0) >= contexts[tid].dead_storage_m3 - 1
            or (
                contexts[tid].initial_storage_m3 <= contexts[tid].dead_storage_m3
                and core.notches.get(tid, 0) == 0
            )
            for tid in order
        )

        if regime == "yala_drought":
            water_saved, gini_before, gini_after = self._compute_yala_metrics(
                order, upstreams, depth, contexts, core
            )
            lead_time_hr = 0.0
        else:
            gini_before = 0.0
            gini_after = 0.0
            # Avoided unnecessary sluice wastage vs. panic-opening all gates
            total_max_possible_release = sum(ctx.max_sluice_vol_24h_m3 for ctx in contexts.values())
            actual_release = sum(core.sluice_vols_m3.values())
            water_saved = (
                float(max(0, total_max_possible_release - actual_release))
                if regime == "maha_moderate"
                else 0.0
            )
            lead_time_hr = self._compute_warning_lead_time_hours(order, upstreams, contexts, core, regime)

        # Generate one high-value contextual counterfactual proof automatically
        counterfactuals: list[CounterfactualProof] = []
        if core.status_name in ("OPTIMAL", "FEASIBLE") and order:
            cf_target: TankId | None = None
            cf_notch: int | None = None
            if regime == "maha_cyclone":
                minor_tanks = [tid for tid in order if contexts[tid].ponrajah_cyclone_infeasible]
                if minor_tanks:
                    cf_target = max(minor_tanks, key=lambda t: contexts[t].inflow_to_sluice_ratio)
                    cf_notch = contexts[cf_target].spec.sluice_notches
            elif regime == "yala_drought":
                cf_target = min(
                    order,
                    key=lambda t: contexts[t].initial_storage_m3 - contexts[t].dead_storage_m3,
                )
                cf_notch = contexts[cf_target].spec.sluice_notches
            else:
                candidates = [
                    tid for tid in order if core.notches.get(tid, 0) < contexts[tid].spec.sluice_notches
                ]
                if candidates:
                    cf_target = max(candidates, key=lambda t: contexts[t].state.fill_pct)
                    cf_notch = contexts[cf_target].spec.sluice_notches

            if cf_target is not None and cf_notch is not None:
                counterfactuals.append(
                    self._prove_counterfactual_with_baseline(
                        order=order,
                        upstreams=upstreams,
                        downstream=downstream,
                        contexts=contexts,
                        baseline=core,
                        regime=regime,
                        query_tank_id=cf_target,
                        force_notch=cf_notch,
                    )
                )

        return CascadeOptimizationResult(
            regime=regime,
            solver_status=core.status_name,  # type: ignore[arg-type]
            solve_ms=core.solve_ms,
            actions=actions,
            crew_dispatches=crew_dispatches,
            counterfactuals=counterfactuals,
            total_water_saved_m3=water_saved,
            yala_equity_gini_before=gini_before,
            yala_equity_gini_after=gini_after,
            ecological_floor_respected=ecological_ok,
            warning_lead_time_hours=lead_time_hr,
            hitl_status="PENDING_HUMAN_APPROVAL",
            approved_by=None,
            approved_at_iso=None,
        )

    def prove_counterfactual(
        self,
        specs: Sequence[TankStaticSpec] | Mapping[TankId, TankStaticSpec],
        states: Sequence[TankDynamicState] | Mapping[TankId, TankDynamicState],
        forecast_rain_24h_mm: float,
        regime: RegimeMode,
        query_tank_id: TankId,
        force_notch: int,
        bids: Sequence[TankBidProposal] | None = None,
    ) -> CounterfactualProof:
        """Clamp `notch[query_tank_id] == force_notch` in CP-SAT and prove consequences in <150ms."""
        specs_map = _normalize_specs(specs)
        states_map = _normalize_states(states)
        if query_tank_id not in specs_map or query_tank_id not in states_map:
            raise ValueError(f"Unknown tank_id '{query_tank_id}' in counterfactual query.")

        order, upstreams, downstream, _ = _topological_order(specs_map)
        contexts = self._build_physics_context(
            order, upstreams, specs_map, states_map, forecast_rain_24h_mm, regime, bids
        )
        baseline = self._solve_core(
            order,
            upstreams,
            downstream,
            contexts,
            regime,
            time_limit_override_s=0.5,
        )
        return self._prove_counterfactual_with_baseline(
            order=order,
            upstreams=upstreams,
            downstream=downstream,
            contexts=contexts,
            baseline=baseline,
            regime=regime,
            query_tank_id=query_tank_id,
            force_notch=force_notch,
        )

    def _prove_counterfactual_with_baseline(
        self,
        order: list[TankId],
        upstreams: Mapping[TankId, list[TankId]],
        downstream: Mapping[TankId, TankId | None],
        contexts: Mapping[TankId, _TankPhysicsContext],
        baseline: _CoreSolveOutput,
        regime: RegimeMode,
        query_tank_id: TankId,
        force_notch: int,
    ) -> CounterfactualProof:
        t0 = time.perf_counter()
        ctx = contexts[query_tank_id]
        spec = ctx.spec
        d_tid = downstream[query_tank_id]

        # Out-of-range physical gate notch request (exceeds discrete sorowwa slots)
        if force_notch < 0 or force_notch > spec.sluice_notches:
            # Run a real CP-SAT solve clamped at physical ceiling to quantify exact cap
            clamped_notch = max(0, min(spec.sluice_notches, force_notch))
            diag = self._solve_core(
                order,
                upstreams,
                downstream,
                contexts,
                regime,
                forced_notch=(query_tank_id, clamped_notch),
                relaxed_diagnostic=True,
                time_limit_override_s=0.5,
            )
            solve_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            delta_stage, delta_fb, delta_def = self._compute_cf_deltas(
                query_tank_id, d_tid, contexts, baseline, diag
            )
            return CounterfactualProof(
                query_tank_id=query_tank_id,
                hypothetical_action=(
                    f"Force {spec.name_en} ({query_tank_id}) sorowwa gate to notch "
                    f"{force_notch}/{spec.sluice_notches}"
                ),
                feasible=False,
                binding_constraint="PHYSICAL_SLUICE_CAPACITY_CAP",
                delta_downstream_stage_m=delta_stage,
                delta_freeboard_m=delta_fb,
                delta_yala_deficit_m3=delta_def,
                solve_ms=solve_ms,
                human_explanation=(
                    f"Physically impossible: {spec.name_en} has a {spec.sluice_diameter_mm} mm sorowwa "
                    f"with only {spec.sluice_notches} notches (Ponrajah max "
                    f"{spec.sluice_q_max_m3s:.3f} m³/s). Notch {force_notch} exceeds physical capacity."
                ),
            )

        hyp_q = (force_notch / spec.sluice_notches) * spec.sluice_q_max_m3s
        hyp_action = (
            f"Force {spec.name_en} ({query_tank_id}) sorowwa gate to notch "
            f"{force_notch}/{spec.sluice_notches} ({hyp_q:.3f} m³/s)"
        )

        strict_cf = self._solve_core(
            order,
            upstreams,
            downstream,
            contexts,
            regime,
            forced_notch=(query_tank_id, force_notch),
            relaxed_diagnostic=False,
            time_limit_override_s=0.5,
        )

        if strict_cf.status_name in ("OPTIMAL", "FEASIBLE"):
            solve_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            delta_stage, delta_fb, delta_def = self._compute_cf_deltas(
                query_tank_id, d_tid, contexts, baseline, strict_cf
            )
            base_n = baseline.notches.get(query_tank_id, 0)
            if force_notch == base_n:
                binding = "NONE_OPTIMAL_ACTION"
                expl = (
                    f"Notch {force_notch}/{spec.sluice_notches} ({hyp_q:.3f} m³/s) is already the "
                    f"CP-SAT optimal schedule for {spec.name_en}; all physical and ecological "
                    f"constraints hold."
                )
            else:
                if regime == "yala_drought" and delta_def > 0:
                    binding = "SUBOPTIMAL_YALA_STORAGE_RESERVE"
                elif delta_fb < -0.05:
                    binding = "DOWNSTREAM_FREEBOARD_MARGIN_REDUCED"
                else:
                    binding = "SUBOPTIMAL_OBJECTIVE_TRADEOFF"
                target_label = contexts[d_tid].spec.name_en if d_tid is not None else spec.name_en
                expl = (
                    f"Feasible under hard invariants, but suboptimal vs. notch "
                    f"{base_n}/{spec.sluice_notches}: shifts {target_label} freeboard by "
                    f"{delta_fb:+.3f} m and alters {spec.name_en} Yala reserve by {-delta_def:+,.0f} m³."
                )
            return CounterfactualProof(
                query_tank_id=query_tank_id,
                hypothetical_action=hyp_action,
                feasible=True,
                binding_constraint=binding,
                delta_downstream_stage_m=delta_stage,
                delta_freeboard_m=delta_fb,
                delta_yala_deficit_m3=delta_def,
                solve_ms=solve_ms,
                human_explanation=expl,
            )

        # Infeasible under strict invariants -> run relaxed CP-SAT diagnostic for binding constraint
        diag_cf = self._solve_core(
            order,
            upstreams,
            downstream,
            contexts,
            regime,
            forced_notch=(query_tank_id, force_notch),
            relaxed_diagnostic=True,
            time_limit_override_s=0.5,
        )
        solve_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        delta_stage, delta_fb, delta_def = self._compute_cf_deltas(
            query_tank_id, d_tid, contexts, baseline, diag_cf
        )

        binding, explanation = self._diagnose_infeasibility(
            query_tank_id=query_tank_id,
            downstream_id=d_tid,
            force_notch=force_notch,
            hyp_q=hyp_q,
            contexts=contexts,
            diag=diag_cf,
            delta_stage=delta_stage,
            delta_fb=delta_fb,
            delta_def=delta_def,
        )

        return CounterfactualProof(
            query_tank_id=query_tank_id,
            hypothetical_action=hyp_action,
            feasible=False,
            binding_constraint=binding,
            delta_downstream_stage_m=delta_stage,
            delta_freeboard_m=delta_fb,
            delta_yala_deficit_m3=delta_def,
            solve_ms=solve_ms,
            human_explanation=explanation,
        )

    def _compute_cf_deltas(
        self,
        query_tank_id: TankId,
        downstream_id: TankId | None,
        contexts: Mapping[TankId, _TankPhysicsContext],
        baseline: _CoreSolveOutput,
        cf: _CoreSolveOutput,
    ) -> tuple[float, float, float]:
        """Compute exact downstream stage, freeboard, and Yala storage deficit deltas."""
        has_down = (
            downstream_id is not None
            and downstream_id in cf.proj_level_m
            and downstream_id in baseline.proj_level_m
        )
        if has_down and downstream_id is not None:
            delta_stage = round(
                cf.proj_level_m[downstream_id] - baseline.proj_level_m[downstream_id],
                4,
            )
            delta_fb = round(-delta_stage, 4)
        else:
            delta_stage = 0.0
            self_stage_delta = cf.proj_level_m.get(query_tank_id, 0.0) - baseline.proj_level_m.get(
                query_tank_id, 0.0
            )
            delta_fb = round(-self_stage_delta, 4)

        base_st = baseline.end_storages_m3.get(query_tank_id, contexts[query_tank_id].initial_storage_m3)
        cf_st = cf.end_storages_m3.get(query_tank_id, contexts[query_tank_id].initial_storage_m3)
        delta_yala_deficit = round(float(base_st - cf_st), 1)
        return delta_stage, delta_fb, delta_yala_deficit

    def _diagnose_infeasibility(
        self,
        query_tank_id: TankId,
        downstream_id: TankId | None,
        force_notch: int,
        hyp_q: float,
        contexts: Mapping[TankId, _TankPhysicsContext],
        diag: _CoreSolveOutput,
        delta_stage: float,
        delta_fb: float,
        delta_def: float,
    ) -> tuple[str, str]:
        """Identify the primary binding physical invariant from CP-SAT diagnostic slacks."""
        ctx = contexts[query_tank_id]
        spec = ctx.spec

        dead_breach = diag.slack_dead_storage_m3.get(query_tank_id, 0)
        dd_breach = diag.slack_drawdown_m3.get(query_tank_id, 0)
        down_fb_breach = diag.slack_downstream_fb_mm.get(downstream_id, 0) if downstream_id is not None else 0
        pon_breach = diag.slack_ponrajah.get(query_tank_id, 0)
        seep_breach = diag.slack_seepage.get(query_tank_id, 0)

        if dead_breach > 0:
            return (
                "KATTAKADUWA_DEAD_STORAGE_FLOOR",
                f"Blocked by hard Kattakaduwa ecological floor: opening {spec.name_en} to notch "
                f"{force_notch}/{spec.sluice_notches} ({hyp_q:.3f} m³/s) breaches dead storage "
                f"({ctx.dead_storage_m3:,} m³) by {dead_breach:,} m³, endangering wetland and wells.",
            )

        if down_fb_breach > 0 and downstream_id is not None:
            d_spec = contexts[downstream_id].spec
            proj_fb_m = diag.proj_fb_mm.get(downstream_id, 0) / 1000.0
            return (
                "DOWNSTREAM_FREEBOARD_VIOLATION",
                f"Blocked by downstream channel safety coupling: releasing {hyp_q:.3f} m³/s from "
                f"{spec.name_en} pushes {d_spec.name_en} projected freeboard to {proj_fb_m:.2f} m "
                f"(below 0.50 m floor; stage {delta_stage:+.3f} m, freeboard {delta_fb:+.3f} m).",
            )

        if dd_breach > 0:
            actual_dd_m = (
                max(
                    (
                        ctx.initial_storage_m3
                        - diag.end_storages_m3.get(query_tank_id, ctx.initial_storage_m3)
                    ),
                    diag.sluice_vols_m3.get(query_tank_id, 0) - ctx.local_inflow_24h_m3 // 2,
                )
                / ctx.local_area_m2
            )
            return (
                "RAPID_DRAWDOWN_SLOPE_LIMIT",
                f"Blocked by earthen bund slope-stability limit: notch {force_notch}/{spec.sluice_notches} "
                f"induces {actual_dd_m:.2f} m/day drawdown, exceeding {spec.name_en}'s safe rate of "
                f"{ctx.effective_max_drawdown_m:.2f} m/day and risking upstream rapid-drawdown slump.",
            )

        if seep_breach > 0:
            return (
                "BUND_SEEPAGE_PIPING_HOLD",
                f"Blocked by active seepage/piping hold: {spec.name_en} bund fragility is "
                f"rho={ctx.state.bund_fragility_rho:.2f} (>= {SEEPAGE_HOLD_RHO_THRESHOLD:.2f}). "
                f"Opening the {spec.sluice_diameter_mm} mm sorowwa risks accelerating conduit piping.",
            )

        if pon_breach > 0:
            pct_evac = min(100.0, (100.0 / max(1.0, ctx.inflow_to_sluice_ratio)))
            return (
                "PHYSICAL_SLUICE_CAPACITY_CAP",
                f"Blocked by Ponrajah physical sluice capacity cap: {spec.name_en}'s "
                f"{spec.sluice_diameter_mm} mm pipe (max {spec.sluice_q_max_m3s:.3f} m³/s = "
                f"{ctx.max_sluice_vol_24h_m3:,} m³/24h) evacuates only {pct_evac:.1f}% of 24h "
                f"cyclone runoff ({ctx.inflow_to_sluice_ratio:.1f}x sluice capacity). "
                f"Pre-release cannot stop spill; issue spill warning instead.",
            )

        # Fallback: inspect any secondary cascade-coupled breach
        for tid, val in diag.slack_downstream_fb_mm.items():
            if val > 0:
                return (
                    "DOWNSTREAM_FREEBOARD_VIOLATION",
                    f"Blocked by cascade-wide downstream freeboard violation at {contexts[tid].spec.name_en} "
                    f"(below 0.50 m safety margin).",
                )
        for tid, val in diag.slack_dead_storage_m3.items():
            if val > 0:
                return (
                    "KATTAKADUWA_DEAD_STORAGE_FLOOR",
                    f"Blocked by Kattakaduwa ecological dead-storage floor at {contexts[tid].spec.name_en}.",
                )

        return (
            "CASCADE_SAFETY_INVARIANT",
            f"Forcing {spec.name_en} to notch {force_notch}/{spec.sluice_notches} violates cascade physical "
            f"invariants (Yala reserve delta {-delta_def:+,.0f} m³).",
        )
