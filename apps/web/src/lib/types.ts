export type Lang = "en" | "si" | "ta";
export type RiskCode = 0 | 1 | 2 | 3;
export type Regime = "maha_cyclone" | "yala_drought";
export type SizeClass = "minor" | "medium" | "major";
export type PlanMode = "plan" | "base";

export interface TankParams {
  capacity_m3: number;
  max_depth_m: number;
  dead_storage_m3: number;
  sluice_diameter_mm: number;
  sluice_q_max_m3s: number;
  sluice_notches: number;
  spill_width_m: number;
  command_ha: number;
  has_gated_spillway: boolean;
  tier: string;
}

export interface TankStatic {
  id: string;
  name_en: string;
  name_si: string | null;
  name_ta: string | null;
  name_source: string;
  nearest_place: string | null;
  lat: number;
  lon: number;
  elevation_m: number | null;
  size_class: SizeClass;
  area_ha: number;
  catchment_km2: number;
  total_catchment_km2: number;
  downstream_id: string | null;
  upstream_ids: string[];
  cascade_id: string;
  buildings_downstream: number | null;
  jrc_occurrence_pct: number | null;
  land_cover_1km: Record<string, number> | null;
  params: TankParams;
}

export interface Cascade {
  id: string;
  name_en: string;
  terminal_id: string;
  tank_ids: string[];
  tank_count: number;
  water_area_ha: number;
}

export interface Registry {
  fingerprint: string;
  study_area: { name: string; bbox: [number, number, number, number]; area_km2: number };
  counts: { tanks: number; cascades: number; multi_tank_cascades: number; by_class: Record<SizeClass, number> };
  topology_source: string;
  earth_engine: boolean;
  satellite: boolean;
  sources: string[];
  cascades: Cascade[];
  tanks: TankStatic[];
}

export interface AppConfig {
  maps_api_key: string | null;
  study_area: Registry["study_area"];
  languages: { code: Lang; label: string }[];
  features: { forecast: boolean; ai: boolean; earth_engine: boolean };
}

export interface LiveInfo {
  now_local: string;
  updated_utc: string;
  radar_pass_utc: string | null;
  spinup_hours: number | null;
  rain_since_pass_mm: number | null;
  forecast_source: string;
  rain_next_72h_mm: number;
  rain_next_10d_mm: number;
  initial_sources: Record<string, number>;
}

export interface ScenarioSummary {
  key: string;
  title_en: string;
  summary_en: string;
  regime: Regime;
  start: string;
  hours: number;
  live?: LiveInfo;
}

export interface FloodTank {
  fill_base: number[];
  fill_plan: number[];
  spill_base: number[];
  spill_plan: number[];
  risk_base: RiskCode[];
  risk_plan: RiskCode[];
  notch_plan: number;
  first_spill_h_base: number | null;
  first_spill_h_plan: number | null;
  first_critical_h_base: number | null;
  first_critical_h_plan: number | null;
  warning_lead_h: number | null;
  min_freeboard_base_m: number;
  min_freeboard_plan_m: number;
  spill_volume_base_m3: number;
  spill_volume_plan_m3: number;
  initial_source: string;
}

export interface DroughtStats {
  delivered_m3: number;
  demand_m3: number;
  satisfaction: number;
  days_at_dead_storage: number;
  dead_storage_day: number | null;
  planted_ha: number;
  harvested_ha: number;
  lost_ha: number;
}

export interface DroughtTank {
  fill_base: number[];
  fill_plan: number[];
  risk_base: RiskCode[];
  risk_plan: RiskCode[];
  bethma_fraction: number;
  ofc_ha: number;
  baseline_fraction: number;
  allocation_source: string;
  base: DroughtStats;
  plan: DroughtStats;
  initial_source: string;
}

export type ScenarioTank = FloodTank | DroughtTank;

export interface PlanAction {
  tank_id: string;
  recommended_notch: number;
  max_notches: number;
  advisory_mode: string;
  explanation_en: string;
  yala_bethma_fraction?: number;
  ofc_switch_ha?: number;
  target_release_m3s?: number;
}

export interface CrewDispatch {
  crew_id: string;
  tank_id: string;
  priority_rank: number;
  eta_minutes: number;
  task_type: string;
  risk_score: number;
  households_protected: number;
}

export interface CascadePlan {
  solver_status: string;
  note?: string | null;
  solve_ms: number;
  forecast_peak_24h_mm?: number;
  actions: PlanAction[];
  crew_dispatches: CrewDispatch[];
}

export interface TimingOption {
  lead_h: number;
  open_at_h: number;
  outflow_m3: number;
  outflow_avoided_m3: number;
  gated_peak_spill_cut_pct: number;
  overtopped: number;
}

export interface ScenarioPayload {
  key: string;
  title_en: string;
  summary_en: string;
  regime: Regime;
  start: string;
  hours: number;
  step_hours: number;
  time: string[];
  basin_rain_mm: number[];
  initial_sources: Record<string, number>;
  spinup?: { radar_pass_utc?: string; from?: string; hours?: number; basin_rain_mm?: number; median_fill_at_pass_pct?: number };
  live?: LiveInfo | null;
  metrics: Record<string, number | string | null | Record<string, number>>;
  timing: TimingOption[];
  cascade_plans: Record<string, CascadePlan>;
  tanks: Record<string, ScenarioTank>;
}

export interface SatelliteObs {
  time?: string;
  month?: string;
  water_ha: number;
  valid_frac?: number;
  satellite?: string;
}

export interface TankDetail extends TankStatic {
  osm_ids: string[];
  perimeter_m: number;
  provenance: Record<string, string>;
  flow_path: [number, number][];
  satellite: { s2_monthly: SatelliteObs[]; s1_ditwah: SatelliteObs[]; s1_yala: SatelliteObs[]; s1_recent?: SatelliteObs[] };
  scenario?: { key: string; initial_observed_utc?: string | null } & ScenarioTank;
  cascade_plan?: {
    cascade_id: string;
    solver_status: string | null;
    note: string | null;
    action: PlanAction | null;
    crew: CrewDispatch[];
  };
}

export interface ForecastPoint {
  lat: number;
  lon: number;
  hours: { time: string; rain_mm: number; rain_prob_pct: number | null; condition: string | null; temp_c: number | null }[];
}

export interface FloodTrigger {
  available: boolean;
  threshold_mm_24h: number;
  max_24h_mm?: number;
  max_24h_start?: string;
  heavy_rain_start?: string | null;
  plan_start?: string | null;
  active_now?: boolean;
}

export interface Forecast {
  provider: string;
  fetched_epoch: number;
  points: ForecastPoint[];
  next_72h_mm: number[];
  trigger?: FloodTrigger;
}

export function isFlood(t: ScenarioTank): t is FloodTank {
  return "spill_plan" in t;
}

export interface FlowFeature {
  type: "Feature";
  geometry: { type: "LineString"; coordinates: [number, number][] };
  properties: { id: string; to: string | null; size_class: SizeClass };
}

export interface FlowCollection {
  type: "FeatureCollection";
  topology_source: string;
  features: FlowFeature[];
}

export interface SensorReading {
  tank_id: string;
  device_id: string;
  seq_no: number;
  ts_epoch_ms: number;
  water_level_m: number;
  rainfall_mm_hr: number;
  is_hardware: boolean;
  kalman_level_m: number | null;
  kalman_trend_m_per_hr: number | null;
  classification: string | null;
  received_utc?: string;
}

export interface SensorTank {
  tank_id: string;
  count: number;
  latest: SensorReading;
}

export interface EdgeReadings {
  readings: SensorReading[];
  tanks: SensorTank[];
  server_utc: string;
}
