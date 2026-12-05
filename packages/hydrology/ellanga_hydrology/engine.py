"""IWMI RR-48 deterministic cascade water-balance ODE engine, SAR assimilation, and physics proofs.

Implements the Jayatilaka et al. (2001/2003) hourly tank-cascade water-balance equations:
  dV_i/dt = P_direct_i + R_catch_i(SCS-CN) + Q_up_spill_i + Q_up_return_i
            - E_i - G_s(h_i, rho_i) - Q_sluice_i - Q_spill_i

100% deterministic physics: zero randomness, strict mass conservation, sub-stepped
spill integration, precision-weighted Sentinel-1C/1D SAR Kalman assimilation, and
exact Ponrajah (1984) minor-tank sluice vs. Cyclone Ditwah runoff proofs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Literal

import numpy as np
from ellanga_contracts.models import (
    RegimeMode,
    RiskLevel,
    SarObservation,
    TankDynamicState,
    TankId,
    TankStaticSpec,
    TankTier,
)
from pydantic import BaseModel, Field

from ellanga_hydrology.thirappane import (
    THIRAPPANE_TANKS,
    TOPOLOGICAL_ORDER,
    area_ha_to_storage_m3,
    orifice_discharge_m3s,
    spill_volume_implicit_m3,
    storage_to_area_ha,
    storage_to_level_m,
)

# Open-water evaporation defaults (mm/day) calibrated to Maha Illuppallama / Anuradhapura dry zone
REGIME_EVAP_MM_DAY: dict[RegimeMode, float] = {
    "maha_cyclone": 2.8,
    "maha_moderate": 3.2,
    "yala_drought": 5.2,
}

# SCS-CN regime parameters: (curve_number, initial_antecedent_rain_mm, min_runoff_coeff, max_runoff_coeff)
REGIME_SCS_CN_PARAMS: dict[RegimeMode, tuple[float, float, float, float]] = {
    "maha_cyclone": (88.0, 75.0, 0.60, 0.75),
    "maha_moderate": (79.0, 32.0, 0.35, 0.58),
    "yala_drought": (64.0, 4.0, 0.15, 0.30),
}

BASE_SEEPAGE_MM_DAY = 4.0  # Healthy earthen bund baseline seepage rate at FSL (IWMI RR-48: 4-7 mm/day)
ANTECEDENT_DECAY_TAU_HR = 72.0  # Dry-zone catchment soil-moisture recession constant (hours)

SeepageSeverity = Literal["none", "watch", "elevated", "critical"]


class SarAssimilationResult(BaseModel):
    """Precision-weighted Sentinel-1C/1D SAR Kalman update with explicit uncertainty & weed diagnostics."""

    updated_state: TankDynamicState
    prior_storage_m3: float = Field(ge=0.0)
    observed_storage_m3: float = Field(ge=0.0)
    posterior_storage_m3: float = Field(ge=0.0)
    kalman_gain: float = Field(ge=0.0, le=1.0)
    innovation_m3: float
    prior_uncertainty_pct: float = Field(ge=0.0, le=100.0)
    effective_obs_uncertainty_pct: float = Field(ge=0.0, le=100.0)
    posterior_uncertainty_pct: float = Field(ge=0.0, le=100.0)
    lower_bound_m3: float = Field(ge=0.0)
    upper_bound_m3: float = Field(ge=0.0)
    weed_interference_flag: bool
    note: str


class SmallSluicePhysicsProof(BaseModel):
    """Deterministic Ponrajah (1984) proof comparing 24h sluice capacity against storm runoff."""

    tank_id: TankId
    tier: TankTier
    sluice_diameter_mm: int = Field(gt=0)
    sluice_q_max_m3s: float = Field(gt=0.0)
    storm_rain_mm_24h: float = Field(gt=0.0)
    runoff_coeff: float = Field(gt=0.0, le=1.0)
    max_sluice_drain_24h_m3: float = Field(ge=0.0)
    direct_rain_on_tank_24h_m3: float = Field(ge=0.0)
    catchment_runoff_24h_m3: float = Field(ge=0.0)
    total_storm_inflow_24h_m3: float = Field(gt=0.0)
    sluice_drain_fraction_of_storm: float = Field(ge=0.0)
    sluice_drain_pct_of_storm: float = Field(ge=0.0)
    sluice_drain_pct_of_capacity: float = Field(ge=0.0)
    storm_to_capacity_ratio: float = Field(ge=0.0)
    can_sluice_prevent_spill: bool
    explanation: str


class HorizonSimulationResult(BaseModel):
    """Complete deterministic hourly cascade simulation output."""

    regime: RegimeMode
    dt_hours: float = Field(gt=0.0)
    steps: int = Field(ge=0)
    trajectory: list[dict[TankId, TankDynamicState]]
    final_states: dict[TankId, TankDynamicState]
    min_freeboard_m: dict[TankId, float]
    peak_water_level_m: dict[TankId, float]
    peak_spill_m3s: dict[TankId, float]
    first_spill_hour: dict[TankId, float | None]
    peak_spill_hour: dict[TankId, float | None]
    total_spill_volume_m3: dict[TankId, float]
    total_sluice_release_m3: dict[TankId, float]
    total_inflow_volume_m3: dict[TankId, float]
    total_evap_volume_m3: dict[TankId, float]
    total_seepage_volume_m3: dict[TankId, float]
    total_return_flow_m3: dict[TankId, float]
    mass_balance_error_m3: dict[TankId, float]
    cascade_mass_balance_error_m3: float
    storage_series_m3: dict[TankId, list[float]] = Field(default_factory=dict)
    spill_series_m3s: dict[TankId, list[float]] = Field(default_factory=dict)
    sluice_series_m3s: dict[TankId, list[float]] = Field(default_factory=dict)
    inflow_series_m3s: dict[TankId, list[float]] = Field(default_factory=dict)


class CascadeComparisonResult(BaseModel):
    """Baseline vs. coordinated sluice schedule comparative verification."""

    baseline: HorizonSimulationResult
    coordinated: HorizonSimulationResult
    delta_min_freeboard_m: dict[TankId, float]
    delta_peak_spill_m3s: dict[TankId, float]
    delta_spill_volume_m3: dict[TankId, float]
    spill_delay_hours: dict[TankId, float | None]
    total_water_saved_m3: float
    ecological_floor_respected_coordinated: bool


def compute_scs_cn_runoff_coeff(antecedent_rain_mm: float, regime: RegimeMode) -> float:
    """Compute bounded SCS-CN marginal runoff coefficient from antecedent catchment wetness.

    Uses USDA SCS-CN marginal derivative dQ/dP = 1 - (S / (P - Ia + S))^2 mapped cleanly into
    verified IWMI RR-48 dry-zone bands:
      - maha_cyclone (saturated AMC-III): 0.60 - 0.75
      - maha_moderate (AMC-II):           0.35 - 0.58
      - yala_drought (dry AMC-I):         0.15 - 0.30
    """
    cn, _, c_min, c_max = REGIME_SCS_CN_PARAMS[regime]
    s_mm = (25_400.0 / cn) - 254.0
    ia_mm = 0.2 * s_mm
    p_eff = max(antecedent_rain_mm - ia_mm, 0.0)
    scs_marginal = 1.0 - (s_mm / (p_eff + s_mm)) ** 2
    return float(c_min + (c_max - c_min) * min(1.0, max(0.0, scs_marginal)))


def topological_sort(tanks: Mapping[TankId, TankStaticSpec]) -> list[TankId]:
    """Upstream-to-downstream order for any cascade forest (Kahn's algorithm); raises on cycles."""
    downstream: dict[TankId, TankId | None] = {}
    indegree: dict[TankId, int] = {tid: 0 for tid in tanks}
    for tid, spec in tanks.items():
        d = spec.downstream_id if spec.downstream_id in tanks else None
        downstream[tid] = d
    for tid, spec in tanks.items():
        for up in spec.upstream_ids:
            if up in tanks and downstream.get(up) is None:
                downstream[up] = tid
    for d in downstream.values():
        if d is not None:
            indegree[d] += 1
    ready = sorted(tid for tid, deg in indegree.items() if deg == 0)
    order: list[TankId] = []
    while ready:
        cur = ready.pop(0)
        order.append(cur)
        nxt = downstream[cur]
        if nxt is not None:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
    if len(order) != len(tanks):
        raise ValueError("Cascade topology contains a cycle; check downstream links")
    return order


def seepage_flow_m3s(spec: TankStaticSpec, storage_m3: float, bund_fragility_rho: float) -> float:
    """Head- and fragility-dependent earthen bund seepage G_s(h_i, rho_i) in m^3/s.

    Nonlinearly intensifies with normalized hydraulic head (h / d_max)^1.5 and internal piping
    fragility rho (1 + 4*rho + 18*rho^2.5), matching healthy Anuradhapura seepage (~5-6 mm/day)
    at rho=0.10 and active sluice-tunnel piping (~65-75 mm/day) at rho>=0.85.
    """
    if storage_m3 <= 0.0:
        return 0.0
    level_m = storage_to_level_m(spec, storage_m3)
    area_m2 = storage_to_area_ha(spec, storage_m3) * 10_000.0
    h_norm = max(level_m / spec.max_depth_m, 0.0)
    rho = min(1.0, max(0.0, float(bund_fragility_rho)))
    fragility_mult = 1.0 + 4.0 * rho + 18.0 * (rho**2.5)
    seep_rate_m_s = (BASE_SEEPAGE_MM_DAY / (1000.0 * 86_400.0)) * (h_norm**1.5) * fragility_mult
    return area_m2 * seep_rate_m_s


def classify_seepage_severity(
    spec: TankStaticSpec,
    level_m: float,
    bund_fragility_rho: float,
) -> SeepageSeverity:
    """Classify earthen bund seepage severity from hydraulic head ratio and fragility rho."""
    h_norm = max(level_m / spec.max_depth_m, 0.0)
    rho = float(np.clip(bund_fragility_rho, 0.0, 1.0))
    hazard_index = rho * min(h_norm**1.5, 1.5)
    if hazard_index >= 0.65 or (rho >= 0.78 and h_norm >= 0.75):
        return "critical"
    if hazard_index >= 0.40 or (rho >= 0.55 and h_norm >= 0.65):
        return "elevated"
    if hazard_index >= 0.22 or (rho >= 0.30 and h_norm >= 0.60):
        return "watch"
    return "none"


def estimate_hours_to_spill(
    spec: TankStaticSpec,
    storage_m3: float,
    net_inflow_m3s: float,
) -> float | None:
    """Deterministic time-to-spill (hours) based on headroom below FSL and current net inflow."""
    if storage_m3 >= spec.capacity_m3:
        return 0.0
    if net_inflow_m3s <= 1e-6:
        return None
    headroom_m3 = spec.capacity_m3 - storage_m3
    hours = headroom_m3 / (net_inflow_m3s * 3600.0)
    if hours > 168.0:
        return None
    return round(hours, 2)


def classify_risk_level(
    spec: TankStaticSpec,
    storage_m3: float,
    water_level_m: float,
    freeboard_m: float,
    outflow_spill_m3s: float,
    bund_fragility_rho: float,
    seepage_severity: SeepageSeverity,
    hours_to_spill: float | None,
    regime: RegimeMode,
) -> RiskLevel:
    """Deterministic multi-hazard tank risk classifier (overtopping, piping seepage, drought floor)."""
    rank: dict[RiskLevel, int] = {"nominal": 0, "watch": 1, "warning": 2, "critical": 3}
    level: RiskLevel = "nominal"

    def _raise(candidate: RiskLevel) -> None:
        nonlocal level
        if rank[candidate] > rank[level]:
            level = candidate

    # 1. Flood / overtopping / spill hazard
    design_freeboard = spec.bund_crest_m - spec.spill_crest_m
    if freeboard_m <= 0.25 or (hours_to_spill is not None and hours_to_spill <= 3.0 and freeboard_m <= 0.45):
        _raise("critical")
    elif (
        freeboard_m <= 0.55
        or outflow_spill_m3s > 0.05
        or (hours_to_spill is not None and hours_to_spill <= 12.0)
    ):
        _raise("warning")
    elif (
        water_level_m >= spec.spill_crest_m - 0.25
        or freeboard_m <= design_freeboard + 0.25
        or (hours_to_spill is not None and hours_to_spill <= 24.0)
    ):
        _raise("watch")

    # 2. Structural bund piping / seepage hazard
    if seepage_severity == "critical" or (outflow_spill_m3s > 0.0 and bund_fragility_rho >= 0.65):
        _raise("critical")
    elif seepage_severity == "elevated":
        _raise("warning")
    elif seepage_severity == "watch":
        _raise("watch")

    # 3. Ecological dead-storage & Yala drought depletion hazard
    fill_ratio = storage_m3 / spec.capacity_m3
    dead_ratio = spec.dead_storage_m3 / spec.capacity_m3
    if fill_ratio <= dead_ratio + 0.02:
        _raise("critical")
    elif regime == "yala_drought" and fill_ratio <= 0.22:
        _raise("warning")
    elif regime == "yala_drought" and fill_ratio <= 0.35:
        _raise("watch")

    return level


def build_tank_state(
    spec: TankStaticSpec,
    timestamp_iso: str,
    storage_m3: float,
    *,
    inflow_m3s: float = 0.0,
    outflow_sluice_m3s: float = 0.0,
    outflow_spill_m3s: float = 0.0,
    return_flow_in_m3s: float = 0.0,
    rainfall_mm_hr: float = 0.0,
    sluice_notch: int = 0,
    bund_fragility_rho: float = 0.10,
    regime: RegimeMode = "maha_moderate",
    sar_last_pass_iso: str | None = None,
    sar_uncertainty_pct: float = 15.0,
    telemetry_source: Literal[
        "esp32_live", "virtual_emitter", "sar_assimilated", "ode_shadow"
    ] = "ode_shadow",
    trust_score: float = 1.0,
    degraded_mode: bool = False,
    evap_and_seep_m3s: float = 0.0,
) -> TankDynamicState:
    """Construct a physically self-consistent TankDynamicState from storage and flux diagnostics."""
    safe_storage = max(0.0, float(storage_m3))
    water_level_m = storage_to_level_m(spec, safe_storage)
    freeboard_m = spec.bund_crest_m - water_level_m
    fill_pct = float(np.clip(100.0 * safe_storage / spec.capacity_m3, 0.0, 130.0))
    seep_sev = classify_seepage_severity(spec, water_level_m, bund_fragility_rho)
    net_inflow = inflow_m3s - outflow_sluice_m3s - outflow_spill_m3s - evap_and_seep_m3s
    hts = estimate_hours_to_spill(spec, safe_storage, net_inflow)
    risk = classify_risk_level(
        spec=spec,
        storage_m3=safe_storage,
        water_level_m=water_level_m,
        freeboard_m=freeboard_m,
        outflow_spill_m3s=outflow_spill_m3s,
        bund_fragility_rho=bund_fragility_rho,
        seepage_severity=seep_sev,
        hours_to_spill=hts,
        regime=regime,
    )
    return TankDynamicState(
        tank_id=spec.id,
        timestamp_iso=timestamp_iso,
        storage_m3=round(safe_storage, 3),
        fill_pct=round(fill_pct, 2),
        water_level_m=round(water_level_m, 4),
        freeboard_m=round(freeboard_m, 4),
        inflow_m3s=round(max(0.0, inflow_m3s), 5),
        outflow_sluice_m3s=round(max(0.0, outflow_sluice_m3s), 5),
        outflow_spill_m3s=round(max(0.0, outflow_spill_m3s), 5),
        return_flow_in_m3s=round(max(0.0, return_flow_in_m3s), 5),
        rainfall_mm_hr=round(max(0.0, rainfall_mm_hr), 3),
        sluice_notch=max(0, int(sluice_notch)),
        bund_fragility_rho=round(float(np.clip(bund_fragility_rho, 0.0, 1.0)), 4),
        seepage_severity=seep_sev,
        sar_last_pass_iso=sar_last_pass_iso,
        sar_uncertainty_pct=round(float(np.clip(sar_uncertainty_pct, 0.0, 60.0)), 2),
        telemetry_source=telemetry_source,
        trust_score=round(float(np.clip(trust_score, 0.0, 1.0)), 3),
        degraded_mode=degraded_mode,
        risk_level=risk,
        hours_to_spill=hts,
    )


class CascadeHydrologyEngine:
    """Deterministic IWMI RR-48 hourly water-balance simulator for the Thirappane 6-tank cascade."""

    def __init__(
        self,
        tanks: Mapping[TankId, TankStaticSpec] | None = None,
        topological_order: Sequence[TankId] | None = None,
    ) -> None:
        self.tanks: dict[TankId, TankStaticSpec] = dict(tanks or THIRAPPANE_TANKS)
        if topological_order is not None:
            self.order: list[TankId] = list(topological_order)
        elif tanks is None:
            self.order = list(TOPOLOGICAL_ORDER)
        else:
            self.order = topological_sort(self.tanks)
        self._validate_topology()

    def _validate_topology(self) -> None:
        order_index = {tid: idx for idx, tid in enumerate(self.order)}
        for tid in self.order:
            if tid not in self.tanks:
                raise ValueError(f"Tank '{tid}' in topological_order missing from tank specs")
            spec = self.tanks[tid]
            for up_id in spec.upstream_ids:
                if up_id not in order_index or order_index[up_id] >= order_index[tid]:
                    raise ValueError(f"Topological violation: upstream '{up_id}' must precede '{tid}'")
            if spec.downstream_id is not None and (
                spec.downstream_id not in order_index or order_index[spec.downstream_id] <= order_index[tid]
            ):
                raise ValueError(
                    f"Topological violation: downstream '{spec.downstream_id}' must follow '{tid}'"
                )

    def assimilate_sar_observation(
        self,
        state: TankDynamicState,
        obs: SarObservation,
        *,
        model_uncertainty_pct: float = 14.0,
        regime: RegimeMode = "maha_moderate",
    ) -> SarAssimilationResult:
        """Precision-weighted Kalman assimilation of 6-day Sentinel-1C/1D SAR volume into ODE state.

        Explicitly accounts for aquatic macrophyte (Salvinia/Eichhornia) backscatter interference
        and small-tank mixed-pixel bias: when weed_interference_flag is set or sar_weed_risk=="high",
        effective observation variance is inflated so Kalman gain drops cleanly and uncertainty bounds
        remain honest rather than silently collapsing.
        """
        if obs.tank_id != state.tank_id:
            raise ValueError(f"Tank mismatch: state is '{state.tank_id}' but SAR obs is '{obs.tank_id}'")
        spec = self.tanks[state.tank_id]

        v_prior = max(0.0, float(state.storage_m3))
        v_obs = (
            float(obs.estimated_volume_m3)
            if obs.estimated_volume_m3 > 0.0
            else area_ha_to_storage_m3(spec, obs.water_area_ha)
        )

        # Effective observation uncertainty incorporating aquatic weed & mixed-pixel penalty
        weed_flag = bool(obs.weed_interference_flag)
        effective_obs_pct = max(float(obs.uncertainty_pct), 5.0)
        if weed_flag:
            effective_obs_pct = min(60.0, effective_obs_pct * 1.5)
        elif spec.sar_weed_risk == "high":
            effective_obs_pct = min(60.0, effective_obs_pct * 1.25)

        prior_pct = float(np.clip(model_uncertainty_pct, 3.0, 50.0))

        # Use floor scale of 5% capacity so near-empty tanks do not create degenerate zero variance
        scale_prior = max(v_prior, 0.05 * spec.capacity_m3)
        scale_obs = max(v_obs, 0.05 * spec.capacity_m3)
        sigma_prior = (prior_pct / 100.0) * scale_prior
        sigma_obs = (effective_obs_pct / 100.0) * scale_obs

        var_prior = sigma_prior**2
        var_obs = sigma_obs**2
        kalman_gain = var_prior / (var_prior + var_obs)

        innovation = v_obs - v_prior
        v_post = max(0.0, v_prior + kalman_gain * innovation)
        sigma_post = math.sqrt((1.0 - kalman_gain) * var_prior)

        # Preserve honest uncertainty floor when weed interference is active
        raw_post_pct = 100.0 * sigma_post / max(v_post, 0.05 * spec.capacity_m3)
        if weed_flag:
            posterior_pct = min(60.0, max(raw_post_pct, min(effective_obs_pct * 0.75, 45.0)))
        else:
            posterior_pct = min(60.0, max(raw_post_pct, 4.0))

        half_width_m3 = (posterior_pct / 100.0) * max(v_post, 0.05 * spec.capacity_m3)
        lower_bound_m3 = max(0.0, v_post - half_width_m3)
        upper_bound_m3 = v_post + half_width_m3

        updated_trust = min(state.trust_score, 0.65) if weed_flag else min(1.0, max(state.trust_score, 0.90))
        degraded = bool(state.degraded_mode or weed_flag or effective_obs_pct >= 35.0)
        reported_sar_unc = min(60.0, max(posterior_pct, effective_obs_pct if weed_flag else posterior_pct))

        updated_state = build_tank_state(
            spec=spec,
            timestamp_iso=state.timestamp_iso,
            storage_m3=v_post,
            inflow_m3s=state.inflow_m3s,
            outflow_sluice_m3s=state.outflow_sluice_m3s,
            outflow_spill_m3s=state.outflow_spill_m3s,
            return_flow_in_m3s=state.return_flow_in_m3s,
            rainfall_mm_hr=state.rainfall_mm_hr,
            sluice_notch=state.sluice_notch,
            bund_fragility_rho=state.bund_fragility_rho,
            regime=regime,
            sar_last_pass_iso=obs.pass_iso,
            sar_uncertainty_pct=reported_sar_unc,
            telemetry_source="sar_assimilated",
            trust_score=updated_trust,
            degraded_mode=degraded,
        )

        if weed_flag:
            note = (
                f"{obs.satellite} pass assimilated with weed-interference attenuation "
                f"(K={kalman_gain:.3f}, eff_unc={effective_obs_pct:.1f}%, "
                f"bounds=[{lower_bound_m3:.0f}, {upper_bound_m3:.0f}] m3)"
            )
        else:
            note = (
                f"{obs.satellite} pass assimilated cleanly "
                f"(K={kalman_gain:.3f}, post_unc={posterior_pct:.1f}%, "
                f"bounds=[{lower_bound_m3:.0f}, {upper_bound_m3:.0f}] m3)"
            )

        return SarAssimilationResult(
            updated_state=updated_state,
            prior_storage_m3=round(v_prior, 3),
            observed_storage_m3=round(v_obs, 3),
            posterior_storage_m3=round(v_post, 3),
            kalman_gain=round(kalman_gain, 4),
            innovation_m3=round(innovation, 3),
            prior_uncertainty_pct=round(prior_pct, 2),
            effective_obs_uncertainty_pct=round(effective_obs_pct, 2),
            posterior_uncertainty_pct=round(posterior_pct, 2),
            lower_bound_m3=round(lower_bound_m3, 2),
            upper_bound_m3=round(upper_bound_m3, 2),
            weed_interference_flag=weed_flag,
            note=note,
        )

    def compute_small_sluice_physics_proof(
        self,
        tank_id: TankId,
        storm_rain_mm_24h: float = 300.0,
        runoff_coeff: float = 0.65,
    ) -> SmallSluicePhysicsProof:
        """Exact Ponrajah (1984) orifice discharge vs. 24-hour storm runoff proof.

        Quantitatively demonstrates why minor DAD tank sorowwa pipes (150-300 mm, 0.069-0.275 m^3/s)
        drain <10% (typically 2.3-3.3%) of a 300 mm Cyclone Ditwah cloudburst and cannot prevent spill.
        """
        spec = self.tanks[tank_id]
        max_sluice_drain_24h_m3 = spec.sluice_q_max_m3s * 86_400.0
        tank_area_m2 = spec.fsl_area_ha * 10_000.0
        catchment_land_m2 = max(spec.catchment_km2 * 1_000_000.0 - tank_area_m2, 0.0)
        rain_m = storm_rain_mm_24h / 1000.0

        direct_rain_m3 = tank_area_m2 * rain_m
        catchment_runoff_m3 = catchment_land_m2 * rain_m * runoff_coeff
        total_storm_inflow_m3 = direct_rain_m3 + catchment_runoff_m3

        drain_frac = max_sluice_drain_24h_m3 / total_storm_inflow_m3
        drain_pct = 100.0 * drain_frac
        cap_pct = 100.0 * max_sluice_drain_24h_m3 / spec.capacity_m3
        storm_cap_ratio = total_storm_inflow_m3 / spec.capacity_m3
        can_prevent = bool(spec.has_gated_spillway and drain_frac >= 0.25)

        if spec.has_gated_spillway:
            explanation = (
                f"{spec.name_en} ({spec.sluice_diameter_mm} mm gated collector, "
                f"Q_max={spec.sluice_q_max_m3s:.2f} m3/s) can pre-release "
                f"{max_sluice_drain_24h_m3:,.0f} m3/24h ({cap_pct:.1f}% of capacity, "
                f"{drain_pct:.2f}% of {storm_rain_mm_24h:.0f} mm local storm inflow "
                f"{total_storm_inflow_m3:,.0f} m3), providing meaningful flood buffering "
                f"though downstream spill warnings remain essential."
            )
        else:
            explanation = (
                f"Ponrajah (1984) physical limit: {spec.name_en}'s {spec.sluice_diameter_mm} mm "
                f"sorowwa (Q_max={spec.sluice_q_max_m3s:.3f} m3/s) drains at most "
                f"{max_sluice_drain_24h_m3:,.0f} m3 over 24h — only {drain_pct:.2f}% of the "
                f"{total_storm_inflow_m3:,.0f} m3 storm inflow ({storm_cap_ratio:.1f}x tank capacity) "
                f"from a {storm_rain_mm_24h:.0f} mm cloudburst (C_r={runoff_coeff:.2f}). "
                f"Small-tank sluice pre-release CANNOT prevent ungated wana overflow."
            )

        return SmallSluicePhysicsProof(
            tank_id=tank_id,
            tier=spec.tier,
            sluice_diameter_mm=spec.sluice_diameter_mm,
            sluice_q_max_m3s=spec.sluice_q_max_m3s,
            storm_rain_mm_24h=storm_rain_mm_24h,
            runoff_coeff=runoff_coeff,
            max_sluice_drain_24h_m3=round(max_sluice_drain_24h_m3, 2),
            direct_rain_on_tank_24h_m3=round(direct_rain_m3, 2),
            catchment_runoff_24h_m3=round(catchment_runoff_m3, 2),
            total_storm_inflow_24h_m3=round(total_storm_inflow_m3, 2),
            sluice_drain_fraction_of_storm=round(drain_frac, 6),
            sluice_drain_pct_of_storm=round(drain_pct, 2),
            sluice_drain_pct_of_capacity=round(cap_pct, 2),
            storm_to_capacity_ratio=round(storm_cap_ratio, 2),
            can_sluice_prevent_spill=can_prevent,
            explanation=explanation,
        )

    def run_horizon(
        self,
        initial_states: Mapping[TankId, TankDynamicState] | Sequence[TankDynamicState],
        rainfall_series_mm_hr: Sequence[float] | Mapping[TankId, Sequence[float]],
        sluice_notches_by_tank: Mapping[TankId, int | Sequence[int]] | None = None,
        regime: RegimeMode = "maha_cyclone",
        dt_hours: float = 1.0,
        *,
        evap_mm_day: float | None = None,
        return_flow_enabled: bool = True,
        evap_series_mm_hr: Sequence[float] | Mapping[TankId, Sequence[float]] | None = None,
        open_water_coeff: float = 1.05,
        record_states: bool = True,
        substeps_high: int = 12,
        substeps_low: int = 2,
    ) -> HorizonSimulationResult:
        """Integrate the IWMI RR-48 cascade water-balance ODE over the rainfall horizon.

        `evap_series_mm_hr` (reference ET0 per hour, shared or per tank) replaces the constant regime
        evaporation when given; open-water evaporation = ET0 * `open_water_coeff`. With
        `record_states=False` only compact numeric series and the final states are produced, which keeps
        basin-scale runs (hundreds of tanks) fast.
        """
        if dt_hours <= 0.0:
            raise ValueError("dt_hours must be strictly positive")

        if isinstance(initial_states, Mapping):
            states_map: dict[TankId, TankDynamicState] = {tid: initial_states[tid] for tid in self.order}
        else:
            by_id = {st.tank_id: st for st in initial_states}
            states_map = {tid: by_id[tid] for tid in self.order}

        # Normalize rainfall series into per-tank lists of uniform length
        if isinstance(rainfall_series_mm_hr, Mapping):
            rain_by_tank: dict[TankId, list[float]] = {
                tid: [max(0.0, float(r)) for r in rainfall_series_mm_hr[tid]] for tid in self.order
            }
            n_steps = len(rain_by_tank[self.order[0]])
            for tid in self.order:
                if len(rain_by_tank[tid]) != n_steps:
                    raise ValueError(f"Rainfall series length mismatch for tank '{tid}'")
        else:
            shared_rain = [max(0.0, float(r)) for r in rainfall_series_mm_hr]
            n_steps = len(shared_rain)
            rain_by_tank = {tid: shared_rain for tid in self.order}

        # Normalize discrete sluice notch schedule per tank
        notches_schedule: dict[TankId, list[int]] = {}
        notch_input = sluice_notches_by_tank or {}
        for tid in self.order:
            spec = self.tanks[tid]
            raw = notch_input.get(tid, states_map[tid].sluice_notch)
            if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
                if len(raw) < n_steps:
                    raise ValueError(
                        f"Sluice notch schedule for '{tid}' shorter than rainfall horizon ({n_steps})"
                    )
                notches_schedule[tid] = [
                    int(np.clip(int(raw[k]), 0, spec.sluice_notches)) for k in range(n_steps)
                ]
            else:
                clamped = int(np.clip(int(raw), 0, spec.sluice_notches))
                notches_schedule[tid] = [clamped] * n_steps

        evap_rate_mm_day = REGIME_EVAP_MM_DAY[regime] if evap_mm_day is None else max(0.0, evap_mm_day)
        evap_m_s = evap_rate_mm_day / (1000.0 * 86_400.0)
        evap_by_tank: dict[TankId, list[float]] | None = None
        if evap_series_mm_hr is not None:
            if isinstance(evap_series_mm_hr, Mapping):
                evap_by_tank = {
                    tid: [max(0.0, float(x)) for x in evap_series_mm_hr[tid]] for tid in self.order
                }
            else:
                shared_evap = [max(0.0, float(x)) for x in evap_series_mm_hr]
                evap_by_tank = {tid: shared_evap for tid in self.order}
            for tid in self.order:
                if len(evap_by_tank[tid]) < n_steps:
                    raise ValueError(
                        f"Evaporation series for '{tid}' shorter than rainfall horizon ({n_steps})"
                    )

        # Antecedent catchment wetness state per tank (mm)
        _, init_ant_mm, _, _ = REGIME_SCS_CN_PARAMS[regime]
        antecedent_mm: dict[TankId, float] = {tid: init_ant_mm for tid in self.order}

        # Exact floating-point storage state (avoiding rounding drift between steps)
        storages: dict[TankId, float] = {tid: float(states_map[tid].storage_m3) for tid in self.order}
        initial_storages: dict[TankId, float] = dict(storages)
        rhos: dict[TankId, float] = {tid: float(states_map[tid].bund_fragility_rho) for tid in self.order}

        # Diagnostics accumulators
        min_freeboard: dict[TankId, float] = {tid: float(states_map[tid].freeboard_m) for tid in self.order}
        peak_level: dict[TankId, float] = {tid: float(states_map[tid].water_level_m) for tid in self.order}
        peak_spill: dict[TankId, float] = {
            tid: float(states_map[tid].outflow_spill_m3s) for tid in self.order
        }
        first_spill_hr: dict[TankId, float | None] = {
            tid: (0.0 if states_map[tid].outflow_spill_m3s > 1e-4 else None) for tid in self.order
        }
        peak_spill_hr: dict[TankId, float | None] = {
            tid: (0.0 if states_map[tid].outflow_spill_m3s > 1e-4 else None) for tid in self.order
        }

        tot_direct_runoff: dict[TankId, float] = {tid: 0.0 for tid in self.order}
        tot_inflow: dict[TankId, float] = {tid: 0.0 for tid in self.order}
        tot_spill: dict[TankId, float] = {tid: 0.0 for tid in self.order}
        tot_sluice: dict[TankId, float] = {tid: 0.0 for tid in self.order}
        tot_evap: dict[TankId, float] = {tid: 0.0 for tid in self.order}
        tot_seep: dict[TankId, float] = {tid: 0.0 for tid in self.order}
        tot_ret_in: dict[TankId, float] = {tid: 0.0 for tid in self.order}

        trajectory: list[dict[TankId, TankDynamicState]] = [dict(states_map)]
        storage_series: dict[TankId, list[float]] = {tid: [] for tid in self.order}
        spill_series: dict[TankId, list[float]] = {tid: [] for tid in self.order}
        sluice_series: dict[TankId, list[float]] = {tid: [] for tid in self.order}
        inflow_series: dict[TankId, list[float]] = {tid: [] for tid in self.order}
        cur_states: dict[TankId, TankDynamicState] = dict(states_map)

        base_ts: dict[TankId, datetime] = {
            tid: datetime.fromisoformat(states_map[tid].timestamp_iso) for tid in self.order
        }

        dt_sec_total = dt_hours * 3600.0
        decay_factor = math.exp(-dt_hours / ANTECEDENT_DECAY_TAU_HR)

        for step_idx in range(n_steps):
            step_rain = {tid: rain_by_tank[tid][step_idx] for tid in self.order}
            step_notches = {tid: notches_schedule[tid][step_idx] for tid in self.order}

            # Choose fine substeps whenever any tank is near/above FSL or heavy storm rainfall occurs
            high_dynamics = any(
                storages[tid] >= 0.90 * self.tanks[tid].capacity_m3 or step_rain[tid] >= 5.0
                for tid in self.order
            )
            n_sub = (
                max(substeps_high, int(math.ceil(dt_hours * substeps_high)))
                if high_dynamics
                else max(substeps_low, int(math.ceil(dt_hours * substeps_low)))
            )
            dt_sub = dt_sec_total / n_sub
            sub_decay = decay_factor ** (1.0 / n_sub)

            step_inflow_vol: dict[TankId, float] = {tid: 0.0 for tid in self.order}
            step_sluice_vol: dict[TankId, float] = {tid: 0.0 for tid in self.order}
            step_spill_vol: dict[TankId, float] = {tid: 0.0 for tid in self.order}
            step_ret_in_vol: dict[TankId, float] = {tid: 0.0 for tid in self.order}
            step_evap_seep_vol: dict[TankId, float] = {tid: 0.0 for tid in self.order}

            for sub_idx in range(n_sub):
                sub_spill_vol: dict[TankId, float] = {}
                sub_sluice_vol: dict[TankId, float] = {}
                elapsed_hr = (step_idx + (sub_idx + 1) / n_sub) * dt_hours

                for tid in self.order:
                    spec = self.tanks[tid]
                    v_cur = storages[tid]
                    rain_mm_hr = step_rain[tid]
                    notch = step_notches[tid]

                    # Update antecedent soil moisture and compute SCS-CN runoff coefficient
                    rain_sub_mm = rain_mm_hr * (dt_sub / 3600.0)
                    antecedent_mm[tid] = antecedent_mm[tid] * sub_decay + rain_sub_mm
                    runoff_coeff = compute_scs_cn_runoff_coeff(antecedent_mm[tid], regime)

                    area_m2 = storage_to_area_ha(spec, v_cur) * 10_000.0
                    land_m2 = max(spec.catchment_km2 * 1_000_000.0 - area_m2, 0.0)
                    rain_m_s = rain_mm_hr / (1000.0 * 3600.0)

                    direct_rain_vol = area_m2 * rain_m_s * dt_sub
                    catchment_runoff_vol = runoff_coeff * land_m2 * rain_m_s * dt_sub

                    up_spill_vol = sum(sub_spill_vol[up_id] for up_id in spec.upstream_ids)
                    up_return_vol = (
                        sum(
                            self.tanks[up_id].return_flow_frac * sub_sluice_vol[up_id]
                            for up_id in spec.upstream_ids
                        )
                        if return_flow_enabled
                        else 0.0
                    )

                    inflow_vol = direct_rain_vol + catchment_runoff_vol + up_spill_vol + up_return_vol
                    v_after_in = v_cur + inflow_vol

                    # Evaluate hydraulic head at midpoint-adjusted pre-outflow storage for stability
                    h_eval = storage_to_level_m(spec, 0.5 * (v_cur + v_after_in))
                    area_eval_m2 = storage_to_area_ha(spec, 0.5 * (v_cur + v_after_in)) * 10_000.0

                    # 1. Evaporation and head/fragility-dependent seepage (bounded by available volume)
                    evap_rate = (
                        evap_by_tank[tid][step_idx] * open_water_coeff / 3_600_000.0
                        if evap_by_tank is not None
                        else evap_m_s
                    )
                    evap_demand = area_eval_m2 * evap_rate * dt_sub
                    seep_demand = seepage_flow_m3s(spec, 0.5 * (v_cur + v_after_in), rhos[tid]) * dt_sub
                    nat_loss_demand = evap_demand + seep_demand
                    if nat_loss_demand > v_after_in and nat_loss_demand > 0.0:
                        scale = v_after_in / nat_loss_demand
                        evap_actual = evap_demand * scale
                        seep_actual = seep_demand * scale
                    else:
                        evap_actual = evap_demand
                        seep_actual = seep_demand

                    v_rem = max(0.0, v_after_in - evap_actual - seep_actual)

                    # 2. Ungated wana weir spill over the sub-step, only above FSL: backward Euler, so a small
                    #    tank under steady inflow settles at its true equilibrium head at any sub-step length
                    spill_actual = spill_volume_implicit_m3(spec, v_rem, dt_sub)
                    v_rem = max(0.0, v_rem - spill_actual)

                    # 3. Sorowwa / gated sluice release (respects hard Kattakaduwa dead-storage sill)
                    if v_rem > spec.dead_storage_m3 and notch > 0:
                        sluice_q = orifice_discharge_m3s(spec, h_eval, notch)
                        sluice_actual = min(sluice_q * dt_sub, max(0.0, v_rem - spec.dead_storage_m3))
                    else:
                        sluice_actual = 0.0

                    v_next = max(0.0, v_rem - sluice_actual)
                    storages[tid] = v_next

                    sub_spill_vol[tid] = spill_actual
                    sub_sluice_vol[tid] = sluice_actual

                    # Accumulate step and horizon fluxes (exact conservation)
                    step_inflow_vol[tid] += inflow_vol
                    step_sluice_vol[tid] += sluice_actual
                    step_spill_vol[tid] += spill_actual
                    step_ret_in_vol[tid] += up_return_vol
                    step_evap_seep_vol[tid] += evap_actual + seep_actual

                    tot_direct_runoff[tid] += direct_rain_vol + catchment_runoff_vol
                    tot_inflow[tid] += inflow_vol
                    tot_spill[tid] += spill_actual
                    tot_sluice[tid] += sluice_actual
                    tot_evap[tid] += evap_actual
                    tot_seep[tid] += seep_actual
                    tot_ret_in[tid] += up_return_vol

                    # Track peak hydraulics & spill-wave timing
                    h_next = storage_to_level_m(spec, v_next)
                    fb_next = spec.bund_crest_m - h_next
                    spill_rate_sub = spill_actual / dt_sub
                    if fb_next < min_freeboard[tid]:
                        min_freeboard[tid] = fb_next
                    if h_next > peak_level[tid]:
                        peak_level[tid] = h_next
                    if spill_rate_sub > 1e-4 and first_spill_hr[tid] is None:
                        first_spill_hr[tid] = round(elapsed_hr, 2)
                    if spill_rate_sub > peak_spill[tid]:
                        peak_spill[tid] = spill_rate_sub
                        peak_spill_hr[tid] = round(elapsed_hr, 2)

            for tid in self.order:
                storage_series[tid].append(round(storages[tid], 2))
                spill_series[tid].append(round(step_spill_vol[tid] / dt_sec_total, 5))
                sluice_series[tid].append(round(step_sluice_vol[tid] / dt_sec_total, 5))
                inflow_series[tid].append(round(step_inflow_vol[tid] / dt_sec_total, 5))

            # Emit hourly TankDynamicState snapshots (only the final step in compact mode)
            if record_states or step_idx == n_steps - 1:
                next_step_states: dict[TankId, TankDynamicState] = {}
                for tid in self.order:
                    spec = self.tanks[tid]
                    prev = cur_states[tid]
                    next_ts = (base_ts[tid] + timedelta(hours=(step_idx + 1) * dt_hours)).isoformat()
                    next_step_states[tid] = build_tank_state(
                        spec=spec,
                        timestamp_iso=next_ts,
                        storage_m3=storages[tid],
                        inflow_m3s=step_inflow_vol[tid] / dt_sec_total,
                        outflow_sluice_m3s=step_sluice_vol[tid] / dt_sec_total,
                        outflow_spill_m3s=step_spill_vol[tid] / dt_sec_total,
                        return_flow_in_m3s=step_ret_in_vol[tid] / dt_sec_total,
                        rainfall_mm_hr=step_rain[tid],
                        sluice_notch=step_notches[tid],
                        bund_fragility_rho=rhos[tid],
                        regime=regime,
                        sar_last_pass_iso=prev.sar_last_pass_iso,
                        sar_uncertainty_pct=prev.sar_uncertainty_pct,
                        telemetry_source=prev.telemetry_source,
                        trust_score=prev.trust_score,
                        degraded_mode=prev.degraded_mode,
                        evap_and_seep_m3s=step_evap_seep_vol[tid] / dt_sec_total,
                    )

                cur_states = next_step_states
                trajectory.append(next_step_states)

        # Compute exact per-tank and whole-cascade mass balance residuals
        mass_err: dict[TankId, float] = {}
        for tid in self.order:
            delta_v = storages[tid] - initial_storages[tid]
            net_flux = tot_inflow[tid] - tot_evap[tid] - tot_seep[tid] - tot_sluice[tid] - tot_spill[tid]
            mass_err[tid] = round(delta_v - net_flux, 9)

        terminal_ids = [tid for tid in self.order if self.tanks[tid].downstream_id is None]
        cascade_delta_v = sum(storages[tid] - initial_storages[tid] for tid in self.order)
        cascade_external_in = sum(tot_direct_runoff[tid] for tid in self.order)
        cascade_losses = sum(tot_evap[tid] + tot_seep[tid] for tid in self.order)
        # Sluice water leaves the cascade except the return-flow share that reaches a downstream tank;
        # a terminal tank's return flow drains out of the system entirely.
        cascade_consumed_irrig = sum(
            (
                1.0
                - (
                    self.tanks[tid].return_flow_frac
                    if return_flow_enabled and self.tanks[tid].downstream_id is not None
                    else 0.0
                )
            )
            * tot_sluice[tid]
            for tid in self.order
        )
        cascade_terminal_spill = sum(tot_spill[tid] for tid in terminal_ids)
        cascade_err = round(
            cascade_delta_v
            - (cascade_external_in - cascade_losses - cascade_consumed_irrig - cascade_terminal_spill),
            9,
        )

        return HorizonSimulationResult(
            regime=regime,
            dt_hours=dt_hours,
            steps=n_steps,
            trajectory=trajectory,
            final_states=cur_states,
            min_freeboard_m={tid: round(min_freeboard[tid], 4) for tid in self.order},
            peak_water_level_m={tid: round(peak_level[tid], 4) for tid in self.order},
            peak_spill_m3s={tid: round(peak_spill[tid], 5) for tid in self.order},
            first_spill_hour=first_spill_hr,
            peak_spill_hour=peak_spill_hr,
            total_spill_volume_m3={tid: round(tot_spill[tid], 2) for tid in self.order},
            total_sluice_release_m3={tid: round(tot_sluice[tid], 2) for tid in self.order},
            total_inflow_volume_m3={tid: round(tot_inflow[tid], 2) for tid in self.order},
            total_evap_volume_m3={tid: round(tot_evap[tid], 2) for tid in self.order},
            total_seepage_volume_m3={tid: round(tot_seep[tid], 2) for tid in self.order},
            total_return_flow_m3={tid: round(tot_ret_in[tid], 2) for tid in self.order},
            mass_balance_error_m3=mass_err,
            cascade_mass_balance_error_m3=cascade_err,
            storage_series_m3=storage_series,
            spill_series_m3s=spill_series,
            sluice_series_m3s=sluice_series,
            inflow_series_m3s=inflow_series,
        )

    def compare_baseline_vs_coordinated(
        self,
        initial_states: Mapping[TankId, TankDynamicState] | Sequence[TankDynamicState],
        rainfall_series_mm_hr: Sequence[float] | Mapping[TankId, Sequence[float]],
        baseline_notches_by_tank: Mapping[TankId, int | Sequence[int]],
        coordinated_notches_by_tank: Mapping[TankId, int | Sequence[int]],
        regime: RegimeMode = "maha_cyclone",
        dt_hours: float = 1.0,
        *,
        evap_mm_day: float | None = None,
    ) -> CascadeComparisonResult:
        """Run paired baseline vs. coordinated schedules and quantify flood/drought deltas."""
        baseline = self.run_horizon(
            initial_states=initial_states,
            rainfall_series_mm_hr=rainfall_series_mm_hr,
            sluice_notches_by_tank=baseline_notches_by_tank,
            regime=regime,
            dt_hours=dt_hours,
            evap_mm_day=evap_mm_day,
        )
        coordinated = self.run_horizon(
            initial_states=initial_states,
            rainfall_series_mm_hr=rainfall_series_mm_hr,
            sluice_notches_by_tank=coordinated_notches_by_tank,
            regime=regime,
            dt_hours=dt_hours,
            evap_mm_day=evap_mm_day,
        )

        delta_fb = {
            tid: round(coordinated.min_freeboard_m[tid] - baseline.min_freeboard_m[tid], 4)
            for tid in self.order
        }
        delta_peak_q = {
            tid: round(coordinated.peak_spill_m3s[tid] - baseline.peak_spill_m3s[tid], 5)
            for tid in self.order
        }
        delta_spill_vol = {
            tid: round(coordinated.total_spill_volume_m3[tid] - baseline.total_spill_volume_m3[tid], 2)
            for tid in self.order
        }

        spill_delay: dict[TankId, float | None] = {}
        for tid in self.order:
            b_hr = baseline.first_spill_hour[tid]
            c_hr = coordinated.first_spill_hour[tid]
            if b_hr is not None and c_hr is not None:
                spill_delay[tid] = round(c_hr - b_hr, 2)
            elif b_hr is not None and c_hr is None:
                spill_delay[tid] = round(baseline.steps * dt_hours - b_hr, 2)
            else:
                spill_delay[tid] = None

        if regime == "yala_drought":
            baseline_final = sum(baseline.final_states[tid].storage_m3 for tid in self.order)
            coord_final = sum(coordinated.final_states[tid].storage_m3 for tid in self.order)
            water_saved = max(0.0, coord_final - baseline_final)
        else:
            terminal_ids = [tid for tid in self.order if self.tanks[tid].downstream_id is None]
            base_term_spill = sum(baseline.total_spill_volume_m3[tid] for tid in terminal_ids)
            coord_term_spill = sum(coordinated.total_spill_volume_m3[tid] for tid in terminal_ids)
            water_saved = max(0.0, base_term_spill - coord_term_spill)

        eco_ok = all(
            coordinated.final_states[tid].storage_m3 >= self.tanks[tid].dead_storage_m3 - 1.0
            for tid in self.order
        )

        return CascadeComparisonResult(
            baseline=baseline,
            coordinated=coordinated,
            delta_min_freeboard_m=delta_fb,
            delta_peak_spill_m3s=delta_peak_q,
            delta_spill_volume_m3=delta_spill_vol,
            spill_delay_hours=spill_delay,
            total_water_saved_m3=round(water_saved, 2),
            ecological_floor_respected_coordinated=eco_ok,
        )
