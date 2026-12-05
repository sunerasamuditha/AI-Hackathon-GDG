"""Frozen Pydantic v2 domain contracts for Ellanga (Thirappane 6-Tank Cascade).

All backend packages, ADK/A2A agents, FastMCP tools, edge ingest, evals, and
TypeScript frontend mirror these exact schemas so parallel workstreams stay
100% contract-compatible without tight coupling.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# Tank identifiers are registry keys (e.g. OSM-derived "way-123456"); the original Thirappane study
# tanks keep their short names ("meegassegama", ...) in the legacy 6-tank specification.
TankId = str

TankTier = Literal["minor_dad", "collector_gated", "major_id"]
RegimeMode = Literal["maha_cyclone", "maha_moderate", "yala_drought"]
RiskLevel = Literal["nominal", "watch", "warning", "critical"]
TelemetrySource = Literal["esp32_live", "virtual_emitter", "sar_assimilated", "ode_shadow"]
FailureModeCode = Literal[
    "FM-01_SILENT_BLACKOUT",
    "FM-02_BYZANTINE_OR_INJECTION",
    "FM-03_SPLIT_BRAIN_MERGE",
    "FM-04_UNACKED_ALERT_ESCALATION",
]


class TankStaticSpec(BaseModel):
    """Physical and institutional specification grounded in IWMI RR-48 / Jayatilaka (2001, 2003)."""

    id: TankId
    name_en: str
    name_si: str
    name_ta: str
    tier: TankTier
    govi_samithiya_en: str
    upstream_ids: list[TankId] = Field(default_factory=list)
    downstream_id: TankId | None = None
    fsl_area_ha: float = Field(gt=0)
    max_depth_m: float = Field(gt=0)
    capacity_m3: float = Field(gt=0)
    dead_storage_m3: float = Field(ge=0, description="Hard Kattakaduwa ecological & drinking-water floor")
    catchment_km2: float = Field(gt=0)
    command_ha: float = Field(gt=0)
    sluice_diameter_mm: int = Field(gt=0)
    sluice_q_max_m3s: float = Field(gt=0, description="Ponrajah 1984 / DAD physical orifice discharge cap")
    sluice_notches: int = Field(ge=1, le=10, default=4)
    spill_crest_m: float = Field(gt=0)
    bund_crest_m: float = Field(gt=0)
    spill_width_m: float = Field(gt=0)
    return_flow_frac: float = Field(ge=0.0, le=0.5, default=0.08)
    max_safe_drawdown_m_per_day: float = Field(gt=0, default=0.35)
    lat: float
    lon: float
    downstream_households: int = Field(ge=0)
    has_gated_spillway: bool = False
    sar_weed_risk: Literal["low", "moderate", "high"] = "moderate"
    citation_note: str = "IWMI RR-48 (Jayatilaka et al., 2001/2003); Arumugam V=0.4*At*d"
    # Basin registry fields (optional so the legacy 6-tank specification still validates)
    cascade_id: str | None = None
    size_class: Literal["minor", "medium", "major"] | None = None
    elevation_m: float | None = None
    buildings_downstream: int | None = None
    provenance: dict[str, str] = Field(default_factory=dict)


class SarObservation(BaseModel):
    """6-day Sentinel-1C/1D SAR water-surface area assimilation record."""

    tank_id: TankId
    pass_iso: str
    satellite: str = "Sentinel-1C"
    water_area_ha: float = Field(ge=0)
    estimated_volume_m3: float = Field(ge=0)
    uncertainty_pct: float = Field(ge=0, le=60)
    vh_threshold_db: float = -15.0
    weed_interference_flag: bool = False
    source: str = "gee_cached_thirappane"


class TankDynamicState(BaseModel):
    """Live or replay hydrological + structural state of a single cascade tank."""

    tank_id: TankId
    timestamp_iso: str
    storage_m3: float = Field(ge=0)
    fill_pct: float = Field(ge=0, le=130)
    water_level_m: float = Field(ge=0)
    freeboard_m: float
    inflow_m3s: float = Field(ge=0)
    outflow_sluice_m3s: float = Field(ge=0)
    outflow_spill_m3s: float = Field(ge=0)
    return_flow_in_m3s: float = Field(ge=0, default=0.0)
    rainfall_mm_hr: float = Field(ge=0, default=0.0)
    sluice_notch: int = Field(ge=0, default=0)
    bund_fragility_rho: float = Field(ge=0.0, le=1.0, default=0.10)
    seepage_severity: Literal["none", "watch", "elevated", "critical"] = "none"
    sar_last_pass_iso: str | None = None
    sar_uncertainty_pct: float = Field(ge=0, le=60, default=15.0)
    telemetry_source: TelemetrySource = "ode_shadow"
    trust_score: float = Field(ge=0.0, le=1.0, default=1.0)
    degraded_mode: bool = False
    risk_level: RiskLevel = "nominal"
    hours_to_spill: float | None = None


class SignedEdgeTelemetry(BaseModel):
    """Shared HMAC-SHA256 telemetry contract for ESP32-S3 HTTP/JSON & virtual emitter."""

    tank_id: TankId
    device_id: str
    seq_no: int = Field(ge=0)
    ts_epoch_ms: int = Field(gt=0)
    water_level_m: float = Field(ge=0.0, le=12.0)
    rainfall_mm_hr: float = Field(ge=0.0, le=300.0)
    toe_moisture_pct: float = Field(ge=0.0, le=100.0)
    battery_mv: int = Field(ge=2500, le=5500, default=4100)
    kalman_residual_m: float = 0.0
    is_hardware: bool = False
    hmac_sha256: str = Field(min_length=16)


class SeepageRubricResult(BaseModel):
    """Calibrated `gemini-decision-1` bund seepage assessment (0 output tokens)."""

    tank_id: TankId
    source_model: str = "gemini-decision-1"
    p_active_piping: float = Field(ge=0.0, le=1.0)
    p_turbid_muddy_seepage: float = Field(ge=0.0, le=1.0)
    p_sluice_undermining: float = Field(ge=0.0, le=1.0)
    p_crest_overtopping: float = Field(ge=0.0, le=1.0)
    p_photo_audio_consistent: float = Field(ge=0.0, le=1.0)
    structural_urgency_0_4: float = Field(ge=0.0, le=4.0)
    sandbag_crew_priority_0_4: float = Field(ge=0.0, le=4.0)
    failure_mode: Literal[
        "clear_seepage",
        "internal_piping",
        "slope_slump",
        "spillway_scour",
        "benign",
    ]
    confidence: float = Field(ge=0.0, le=1.0)
    mutated_rho: float = Field(ge=0.0, le=1.0)
    recommended_action: str
    latency_ms: float = Field(ge=0.0, default=0.0)


class TankBidProposal(BaseModel):
    """Per-tank Govi Samithiya structured bid inside bounded A2A negotiation."""

    tank_id: TankId
    round_num: int = Field(ge=1, le=3)
    agent_id: str
    min_safe_storage_m3: float = Field(ge=0)
    marginal_water_value_lkr_m3: float = Field(ge=0)
    pre_release_offer_m3: float = Field(ge=0)
    requested_yala_hedge_m3: float = Field(ge=0)
    crop_stage: Literal["land_prep", "vegetative", "flowering", "harvest", "fallow_yala"]
    rationale_en: str
    veto_flag: bool = False


class NegotiationRound(BaseModel):
    """One round of multi-tank A2A stakeholder negotiation."""

    round_num: int = Field(ge=1, le=3)
    bids: list[TankBidProposal]
    converged: bool = False
    arbitrator_summary: str = ""
    a2a_message_count: int = 0


class SluiceActionPlan(BaseModel):
    """Physically verified discrete sorowwa gate schedule per tank."""

    tank_id: TankId
    recommended_notch: int = Field(ge=0)
    max_notches: int = Field(ge=1)
    target_release_m3s: float = Field(ge=0)
    physical_q_max_m3s: float = Field(gt=0)
    pre_release_feasible: bool
    advisory_mode: Literal[
        "sluice_pre_release",
        "spill_warning_only",
        "seepage_relief_hold",
        "yala_bethma_allocation",
        "conserve_dead_storage",
    ]
    yala_bethma_fraction: float = Field(ge=0.0, le=1.0, default=1.0)
    ofc_switch_ha: float = Field(ge=0.0, default=0.0)
    explanation_en: str


class CrewDispatchAssignment(BaseModel):
    """OR-Tools CP-SAT sandbag / bund-inspection crew assignment."""

    crew_id: str
    tank_id: TankId
    priority_rank: int = Field(ge=1)
    eta_minutes: int = Field(ge=0)
    task_type: Literal["sandbag_piping", "spillway_debris_clear", "sluice_inspection", "gauge_verify"]
    risk_score: float = Field(ge=0.0)
    households_protected: int = Field(ge=0)


class CounterfactualProof(BaseModel):
    """Exact CP-SAT counterfactual explanation answering 'Why not release more?'"""

    query_tank_id: TankId
    hypothetical_action: str
    feasible: bool
    binding_constraint: str
    delta_downstream_stage_m: float
    delta_freeboard_m: float
    delta_yala_deficit_m3: float
    solve_ms: float = Field(ge=0.0)
    human_explanation: str


class CascadeOptimizationResult(BaseModel):
    """Complete deterministic OR-Tools CP-SAT verification output."""

    regime: RegimeMode
    # UNKNOWN: the time limit ended before any plan; MODEL_INVALID: a bug, never a property of the storm
    solver_status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"]
    solve_ms: float = Field(ge=0.0)
    actions: list[SluiceActionPlan]
    crew_dispatches: list[CrewDispatchAssignment] = Field(default_factory=list)
    counterfactuals: list[CounterfactualProof] = Field(default_factory=list)
    total_water_saved_m3: float = Field(ge=0.0, default=0.0)
    yala_equity_gini_before: float = Field(ge=0.0, le=1.0, default=0.0)
    yala_equity_gini_after: float = Field(ge=0.0, le=1.0, default=0.0)
    ecological_floor_respected: bool = True
    warning_lead_time_hours: float = Field(ge=0.0, default=0.0)
    hitl_status: Literal["PENDING_HUMAN_APPROVAL", "APPROVED", "OVERRIDDEN"] = "PENDING_HUMAN_APPROVAL"
    approved_by: str | None = None
    approved_at_iso: str | None = None


class FailureModeEvent(BaseModel):
    """Live runtime trace emitted by Ellanga's reliability & security guards."""

    event_id: str
    code: FailureModeCode
    tank_id: TankId | None = None
    timestamp_iso: str
    trigger: str
    detected_by: str
    mitigation_action: str
    blocked_or_healed: bool = True
    trace_id: str


class AlertBriefing(BaseModel):
    """Audited <=20s Sinhala / Sri Lankan Tamil / English alert briefing."""

    alert_id: str
    tank_id: TankId
    lang: Literal["en", "si", "ta"]
    severity: RiskLevel
    text: str
    word_count: int = Field(ge=0)
    estimated_seconds: float = Field(ge=0.0)
    lexical_audit_passed: bool
    blocked_indian_tamil_terms: list[str] = Field(default_factory=list)
    semantic_fidelity_score: float = Field(ge=0.0, le=1.0)
    voice_id: str = ""
    audio_b64_wav: str | None = None
    signed_sha256: str
    delivery_status: Literal["dispatched", "escalated_local_siren", "queued_offline"] = "dispatched"


class CascadeSnapshot(BaseModel):
    """Single canonical SSE / REST read model powering all 4 Ellanga web faces."""

    workspace_id: str = "thirappane-default"
    virtual_clock_iso: str
    regime: RegimeMode
    scenario_name: str
    offline_mode_simulated: bool = False
    tanks_static: list[TankStaticSpec] = Field(default_factory=list)
    tanks_state: list[TankDynamicState]
    sar_observations: list[SarObservation] = Field(default_factory=list)
    negotiation_rounds: list[NegotiationRound] = Field(default_factory=list)
    optimization: CascadeOptimizationResult | None = None
    recent_seepage_reports: list[SeepageRubricResult] = Field(default_factory=list)
    failure_mode_events: list[FailureModeEvent] = Field(default_factory=list)
    alerts: list[AlertBriefing] = Field(default_factory=list)
    active_trace_ids: list[str] = Field(default_factory=list)
