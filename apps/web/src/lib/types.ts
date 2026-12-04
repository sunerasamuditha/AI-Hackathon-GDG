/**
 * Frozen TypeScript mirrors of `packages/contracts/ellanga_contracts/models.py`.
 * Shared across Agents G1 (PWA core & Faces 2-4) and G2 (Face 1 2D/3D Spatial Twin).
 */

export type TankId =
  | "badugama"
  | "vendarankulama"
  | "bulankulama"
  | "meegassegama"
  | "alisthana"
  | "thirappane";

export type TankTier = "minor_dad" | "collector_gated";
export type RegimeMode = "maha_cyclone" | "maha_moderate" | "yala_drought";
export type RiskLevel = "nominal" | "watch" | "warning" | "critical";
export type TelemetrySource = "esp32_live" | "virtual_emitter" | "sar_assimilated" | "ode_shadow";
export type AlertLang = "en" | "si" | "ta";

export type FailureModeCode =
  | "FM-01_SILENT_BLACKOUT"
  | "FM-02_BYZANTINE_OR_INJECTION"
  | "FM-03_SPLIT_BRAIN_MERGE"
  | "FM-04_UNACKED_ALERT_ESCALATION";

export interface TankStaticSpec {
  id: TankId;
  name_en: string;
  name_si: string;
  name_ta: string;
  tier: TankTier;
  govi_samithiya_en: string;
  upstream_ids: TankId[];
  downstream_id: TankId | null;
  fsl_area_ha: number;
  max_depth_m: number;
  capacity_m3: number;
  dead_storage_m3: number;
  catchment_km2: number;
  command_ha: number;
  sluice_diameter_mm: number;
  sluice_q_max_m3s: number;
  sluice_notches: number;
  spill_crest_m: number;
  bund_crest_m: number;
  spill_width_m: number;
  return_flow_frac: number;
  max_safe_drawdown_m_per_day: number;
  lat: number;
  lon: number;
  downstream_households: number;
  has_gated_spillway: boolean;
  sar_weed_risk: "low" | "moderate" | "high";
  citation_note: string;
}

export interface SarObservation {
  tank_id: TankId;
  pass_iso: string;
  satellite: "Sentinel-1C" | "Sentinel-1D";
  water_area_ha: number;
  estimated_volume_m3: number;
  uncertainty_pct: number;
  vh_threshold_db: number;
  weed_interference_flag: boolean;
  source: "gee_live" | "gee_cached_thirappane" | "planetary_computer_rtc";
}

export interface TankDynamicState {
  tank_id: TankId;
  timestamp_iso: string;
  storage_m3: number;
  fill_pct: number;
  water_level_m: number;
  freeboard_m: number;
  inflow_m3s: number;
  outflow_sluice_m3s: number;
  outflow_spill_m3s: number;
  return_flow_in_m3s: number;
  rainfall_mm_hr: number;
  sluice_notch: number;
  bund_fragility_rho: number;
  seepage_severity: "none" | "watch" | "elevated" | "critical";
  sar_last_pass_iso: string | null;
  sar_uncertainty_pct: number;
  telemetry_source: TelemetrySource;
  trust_score: number;
  degraded_mode: boolean;
  risk_level: RiskLevel;
  hours_to_spill: number | null;
}

export interface SeepageRubricResult {
  tank_id: TankId;
  source_model: string;
  p_active_piping: number;
  p_turbid_muddy_seepage: number;
  p_sluice_undermining: number;
  p_crest_overtopping: number;
  p_photo_audio_consistent: number;
  structural_urgency_0_4: number;
  sandbag_crew_priority_0_4: number;
  failure_mode: "clear_seepage" | "internal_piping" | "slope_slump" | "spillway_scour" | "benign";
  confidence: number;
  mutated_rho: number;
  recommended_action: string;
  latency_ms: number;
}

export interface TankBidProposal {
  tank_id: TankId;
  round_num: number;
  agent_id: string;
  min_safe_storage_m3: number;
  marginal_water_value_lkr_m3: number;
  pre_release_offer_m3: number;
  requested_yala_hedge_m3: number;
  crop_stage: "land_prep" | "vegetative" | "flowering" | "harvest" | "fallow_yala";
  rationale_en: string;
  veto_flag: boolean;
}

export interface NegotiationRound {
  round_num: number;
  bids: TankBidProposal[];
  converged: boolean;
  arbitrator_summary: string;
  a2a_message_count: number;
}

export interface SluiceActionPlan {
  tank_id: TankId;
  recommended_notch: number;
  max_notches: number;
  target_release_m3s: number;
  physical_q_max_m3s: number;
  pre_release_feasible: boolean;
  advisory_mode:
    | "sluice_pre_release"
    | "spill_warning_only"
    | "seepage_relief_hold"
    | "yala_bethma_allocation"
    | "conserve_dead_storage";
  yala_bethma_fraction: number;
  ofc_switch_ha: number;
  explanation_en: string;
}

export interface CrewDispatchAssignment {
  crew_id: string;
  tank_id: TankId;
  priority_rank: number;
  eta_minutes: number;
  task_type: "sandbag_piping" | "spillway_debris_clear" | "sluice_inspection" | "gauge_verify";
  risk_score: number;
  households_protected: number;
}

export interface CounterfactualProof {
  query_tank_id: TankId;
  hypothetical_action: string;
  feasible: boolean;
  binding_constraint: string;
  delta_downstream_stage_m: number;
  delta_freeboard_m: number;
  delta_yala_deficit_m3: number;
  solve_ms: number;
  human_explanation: string;
}

export interface CascadeOptimizationResult {
  regime: RegimeMode;
  solver_status: "OPTIMAL" | "FEASIBLE" | "INFEASIBLE";
  solve_ms: number;
  actions: SluiceActionPlan[];
  crew_dispatches: CrewDispatchAssignment[];
  counterfactuals: CounterfactualProof[];
  total_water_saved_m3: number;
  yala_equity_gini_before: number;
  yala_equity_gini_after: number;
  ecological_floor_respected: boolean;
  warning_lead_time_hours: number;
  hitl_status: "PENDING_HUMAN_APPROVAL" | "APPROVED" | "OVERRIDDEN";
  approved_by: string | null;
  approved_at_iso: string | null;
}

export interface FailureModeEvent {
  event_id: string;
  code: FailureModeCode;
  tank_id: TankId | null;
  timestamp_iso: string;
  trigger: string;
  detected_by: string;
  mitigation_action: string;
  blocked_or_healed: boolean;
  trace_id: string;
}

export interface AlertBriefing {
  alert_id: string;
  tank_id: TankId;
  lang: AlertLang;
  severity: RiskLevel;
  text: string;
  word_count: number;
  estimated_seconds: number;
  lexical_audit_passed: boolean;
  blocked_indian_tamil_terms: string[];
  semantic_fidelity_score: number;
  voice_id: string;
  audio_b64_wav: string | null;
  signed_sha256: string;
  delivery_status: "dispatched" | "escalated_local_siren" | "queued_offline";
}

export interface CascadeSnapshot {
  workspace_id: string;
  virtual_clock_iso: string;
  regime: RegimeMode;
  scenario_name: string;
  offline_mode_simulated: boolean;
  tanks_static: TankStaticSpec[];
  tanks_state: TankDynamicState[];
  sar_observations: SarObservation[];
  negotiation_rounds: NegotiationRound[];
  optimization: CascadeOptimizationResult | null;
  recent_seepage_reports: SeepageRubricResult[];
  failure_mode_events: FailureModeEvent[];
  alerts: AlertBriefing[];
  active_trace_ids: string[];
}

export interface DemTankElevation {
  tank_id: TankId;
  name_en: string;
  center_row_col: [number, number];
  basin_cell_count: number;
  bund_cell_count: number;
  raw_copernicus_median_m_asl: number;
  bed_floor_m_asl: number;
  spill_crest_m_asl: number;
  bund_crest_m_asl: number;
  max_depth_m: number;
  fsl_area_ha: number;
  capacity_m3: number;
}

export interface DemDrainagePath {
  from_tank_id: TankId;
  to_tank_id: TankId;
  start_row_col: [number, number];
  end_row_col: [number, number];
  head_drop_m: number;
  cells: [number, number][];
}

export interface DemGridData {
  schema_version: string;
  name: string;
  grid: {
    rows: number;
    cols: number;
    row_order: string;
    col_order: string;
    vertical_units: string;
    cell_size_x_m: number;
    cell_size_y_m: number;
  };
  bounds: {
    local_enu_m: {
      x_min_m: number;
      x_max_m: number;
      z_min_m: number;
      z_max_m: number;
    };
  };
  provenance: {
    provider: string;
    points_fetched: number;
    is_real_copernicus_dem: boolean;
    conditioned_stats_m_asl: { min: number; max: number; mean: number };
  };
  tank_elevations: Record<TankId, DemTankElevation>;
  basin_masks: Record<TankId, [number, number][]>;
  drainage_paths: DemDrainagePath[];
  elevation_m_asl: number[][];
}
