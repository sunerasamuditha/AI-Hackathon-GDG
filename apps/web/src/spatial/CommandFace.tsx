import React, { useEffect, useId, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  Droplets,
  Gauge,
  Layers,
  Map as MapIcon,
  Mountain,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Users,
  Wrench,
} from "lucide-react";
import { ellangaApi } from "../lib/api";
import type {
  AlertLang,
  CascadeSnapshot,
  CounterfactualProof,
  RiskLevel,
  SarObservation,
  TankDynamicState,
  TankId,
  TankStaticSpec,
} from "../lib/types";
import { Cascade2DGraph } from "./Cascade2DGraph";
import { Thirappane3DTwin } from "./Thirappane3DTwin";
import "./spatial.css";

export interface CommandFaceProps {
  snapshot: CascadeSnapshot;
  lang: AlertLang;
  selectedTankId: TankId;
  onSelectTank: (tankId: TankId) => void;
  onRunNegotiation: () => Promise<void>;
  onApproveHitl: (approvedBy: string) => Promise<void>;
  onStepClock: (hours: number) => Promise<void>;
  busy: boolean;
}

interface SluicePhysicsProof {
  tank_id: TankId;
  tier: string;
  sluice_diameter_mm: number;
  sluice_q_max_m3s: number;
  storm_rain_mm_24h: number;
  runoff_coeff: number;
  max_sluice_drain_24h_m3: number;
  direct_rain_on_tank_24h_m3: number;
  catchment_runoff_24h_m3: number;
  total_storm_inflow_24h_m3: number;
  sluice_drain_fraction_of_storm: number;
  sluice_drain_pct_of_storm: number;
  sluice_drain_pct_of_capacity: number;
  storm_to_capacity_ratio: number;
  can_sluice_prevent_spill: boolean;
  explanation: string;
}

function riskPillClass(risk: RiskLevel): string {
  switch (risk) {
    case "critical":
      return "sp-pill sp-pill-danger";
    case "warning":
      return "sp-pill sp-pill-terracotta";
    case "watch":
      return "sp-pill sp-pill-warn";
    default:
      return "sp-pill sp-pill-ok";
  }
}

function regimeBadgeMeta(regime: CascadeSnapshot["regime"]): { label: string; cls: string } {
  switch (regime) {
    case "maha_cyclone":
      return { label: "MAHA CYCLONE", cls: "sp-pill sp-pill-danger" };
    case "yala_drought":
      return { label: "YALA DROUGHT", cls: "sp-pill sp-pill-warn" };
    case "maha_moderate":
    default:
      return { label: "MAHA MODERATE", cls: "sp-pill sp-pill-accent" };
  }
}

function formatAdvisoryMode(mode: string): string {
  return mode.replace(/_/g, " ").toUpperCase();
}

function formatIsoShort(iso: string | null): string {
  if (!iso) return "N/A";
  const idx = iso.indexOf("T");
  if (idx === -1) return iso;
  return `${iso.slice(0, idx)} ${iso.slice(idx + 1, idx + 6)}Z`;
}

function formatNumber(n: number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(Math.round(n));
}

export function CommandFace({
  snapshot,
  lang,
  selectedTankId,
  onSelectTank,
  onRunNegotiation,
  onApproveHitl,
  onStepClock,
  busy,
}: CommandFaceProps): React.JSX.Element {
  const [viewMode, setViewMode] = useState<"2d" | "3d">("2d");

  // Ponrajah (1984) Sluice Physics Proof state
  const [sluiceProof, setSluiceProof] = useState<SluicePhysicsProof | null>(null);
  const [sluiceLoading, setSluiceLoading] = useState(false);
  const [sluiceError, setSluiceError] = useState<string | null>(null);

  // CP-SAT Counterfactual state
  const [forceNotch, setForceNotch] = useState<number>(4);
  const [counterfactual, setCounterfactual] = useState<CounterfactualProof | null>(null);
  const [cfLoading, setCfLoading] = useState(false);
  const [cfError, setCfError] = useState<string | null>(null);

  // HITL Engineer Approval state
  const [engineerName, setEngineerName] = useState<string>("Eng. K. Bandara (DAD Anuradhapura)");
  const [statusAnnouncement, setStatusAnnouncement] = useState<string>("");

  const notchInputId = useId();
  const engineerInputId = useId();

  const specsById = useMemo(() => {
    const map = new Map<TankId, TankStaticSpec>();
    for (const s of snapshot.tanks_static) map.set(s.id, s);
    return map;
  }, [snapshot.tanks_static]);

  const statesById = useMemo(() => {
    const map = new Map<TankId, TankDynamicState>();
    for (const st of snapshot.tanks_state) map.set(st.tank_id, st);
    return map;
  }, [snapshot.tanks_state]);

  const selectedSpec = specsById.get(selectedTankId) ?? snapshot.tanks_static[0];
  const selectedState = statesById.get(selectedTankId) ?? snapshot.tanks_state[0];

  const selectedSar: SarObservation | null = useMemo(() => {
    let best: SarObservation | null = null;
    for (const obs of snapshot.sar_observations) {
      if (obs.tank_id !== selectedTankId) continue;
      if (!best || obs.pass_iso > best.pass_iso) best = obs;
    }
    return best;
  }, [snapshot.sar_observations, selectedTankId]);

  // Keep counterfactual slider clamped & reset stale proofs on tank switch
  useEffect(() => {
    if (!selectedSpec) return;
    setForceNotch((prev) => Math.min(prev, selectedSpec.sluice_notches));
    if (sluiceProof && sluiceProof.tank_id !== selectedSpec.id) {
      setSluiceProof(null);
      setSluiceError(null);
    }
    if (counterfactual && counterfactual.query_tank_id !== selectedSpec.id) {
      setCounterfactual(null);
      setCfError(null);
    }
  }, [selectedSpec, sluiceProof, counterfactual]);

  const degradedTanks = useMemo(
    () => snapshot.tanks_state.filter((s) => s.degraded_mode),
    [snapshot.tanks_state]
  );

  const regimeMeta = regimeBadgeMeta(snapshot.regime);
  const opt = snapshot.optimization;

  const handleVerifySluicePhysics = async (): Promise<void> => {
    if (!selectedSpec) return;
    setSluiceLoading(true);
    setSluiceError(null);
    try {
      const res = (await ellangaApi.computeSluiceProof(selectedSpec.id, 300)) as unknown as SluicePhysicsProof;
      setSluiceProof(res);
      setStatusAnnouncement(
        `Ponrajah 1984 proof computed for ${selectedSpec.name_en}: ${res.sluice_drain_pct_of_storm.toFixed(2)}% of 300 mm storm inflow.`
      );
    } catch (err: unknown) {
      setSluiceError(err instanceof Error ? err.message : "Failed to compute sluice physics proof");
    } finally {
      setSluiceLoading(false);
    }
  };

  const handleRunCounterfactual = async (targetNotch: number = forceNotch): Promise<void> => {
    if (!selectedSpec) return;
    setCfLoading(true);
    setCfError(null);
    try {
      const proof = await ellangaApi.proveCounterfactual(
        selectedSpec.id,
        targetNotch,
        snapshot.workspace_id
      );
      setCounterfactual(proof);
      setStatusAnnouncement(
        `CP-SAT counterfactual for ${selectedSpec.name_en} notch ${targetNotch}: ${proof.feasible ? "feasible" : "infeasible"} in ${proof.solve_ms.toFixed(1)} milliseconds.`
      );
    } catch (err: unknown) {
      setCfError(err instanceof Error ? err.message : "Failed to compute CP-SAT counterfactual");
    } finally {
      setCfLoading(false);
    }
  };

  const handleHitlSubmit = async (ev: React.FormEvent<HTMLFormElement>): Promise<void> => {
    ev.preventDefault();
    const cleaned = engineerName.trim();
    if (cleaned.length < 2 || busy || !opt) return;
    await onApproveHitl(cleaned);
    setStatusAnnouncement(`Gate schedule approved by ${cleaned}.`);
  };

  const giniReductionPct =
    opt && opt.yala_equity_gini_before > 0
      ? ((opt.yala_equity_gini_before - opt.yala_equity_gini_after) / opt.yala_equity_gini_before) * 100
      : 0;

  return (
    <div className="sp-root">
      {/* Screen-reader polite status announcements */}
      <div className="sp-sr-only" aria-live="polite" aria-atomic="true">
        {statusAnnouncement}
      </div>

      {/* Top Dual-View Switcher & Cascade Clock Bar */}
      <div className="sp-toolbar">
        <div className="sp-toolbar-group">
          <div className="sp-segmented" role="group" aria-label="Spatial Twin View Mode">
            <button
              type="button"
              className="sp-seg-btn"
              aria-pressed={viewMode === "2d"}
              onClick={() => setViewMode("2d")}
            >
              <MapIcon size={15} aria-hidden="true" />
              2D Cascade Topology
            </button>
            <button
              type="button"
              className="sp-seg-btn"
              aria-pressed={viewMode === "3d"}
              onClick={() => setViewMode("3d")}
            >
              <Mountain size={15} aria-hidden="true" />
              3D Copernicus DEM Twin
            </button>
          </div>

          <span className={regimeMeta.cls}>{regimeMeta.label}</span>
          <span className="sp-pill sp-mono">
            <Clock size={12} aria-hidden="true" />
            {formatIsoShort(snapshot.virtual_clock_iso)}
          </span>
          {degradedTanks.length > 0 ? (
            <span className="sp-pill sp-pill-danger sp-mono">
              <ShieldAlert size={12} aria-hidden="true" />
              FM-01 SHADOW ({degradedTanks.length})
            </span>
          ) : null}
        </div>

        <div className="sp-toolbar-group">
          <button
            type="button"
            className="sp-btn sp-btn-sm"
            disabled={busy}
            onClick={() => void onStepClock(1)}
          >
            +1h ODE Step
          </button>
          <button
            type="button"
            className="sp-btn sp-btn-sm"
            disabled={busy}
            onClick={() => void onStepClock(6)}
          >
            +6h ODE Step
          </button>
          <button
            type="button"
            className="sp-btn sp-btn-primary sp-btn-sm"
            disabled={busy}
            onClick={() => void onRunNegotiation()}
          >
            <Sparkles size={13} aria-hidden="true" />
            {busy ? "Running…" : "Negotiate & Solve CP-SAT"}
          </button>
        </div>
      </div>

      {/* Primary Two-Column Layout: Spatial Stage + Selected Tank Inspector */}
      <div className="sp-main-grid">
        {/* Left: Dual-View 2D Hydro-Graph or 3D Three.js Copernicus DEM Twin */}
        <div>
          {viewMode === "2d" ? (
            <Cascade2DGraph
              snapshot={snapshot}
              lang={lang}
              selectedTankId={selectedTankId}
              onSelectTank={onSelectTank}
            />
          ) : (
            <Thirappane3DTwin
              snapshot={snapshot}
              lang={lang}
              selectedTankId={selectedTankId}
              onSelectTank={onSelectTank}
              onSwitchTo2D={() => setViewMode("2d")}
            />
          )}
        </div>

        {/* Right: Selected Tank Inspector + Ponrajah Proof + Counterfactual Tester */}
        {selectedSpec && selectedState ? (
          <aside className="sp-inspector" aria-label="Selected Tank Inspector and Physics Controls">
            <div className="sp-card" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
              {/* Trilingual Tank Header */}
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "0.5rem" }}>
                <div>
                  <h2 style={{ margin: 0, fontSize: "1.05rem", fontWeight: 700 }}>
                    {selectedSpec.name_en}
                  </h2>
                  <p className="sp-muted" style={{ margin: "0.2rem 0 0", fontSize: "0.82rem" }}>
                    <span lang="si">{selectedSpec.name_si}</span>
                    {" · "}
                    <span lang="ta">{selectedSpec.name_ta}</span>
                  </p>
                  <p className="sp-muted" style={{ margin: "0.18rem 0 0", fontSize: "0.74rem" }}>
                    {selectedSpec.govi_samithiya_en} ·{" "}
                    {selectedSpec.has_gated_spillway ? "Gated Collector (ID)" : "Minor Tank (DAD · Ungated Wana)"}
                  </p>
                </div>
                <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "0.3rem" }}>
                  <span className={riskPillClass(selectedState.risk_level)}>
                    {selectedState.risk_level.toUpperCase()}
                  </span>
                  {selectedState.degraded_mode ? (
                    <span className="sp-pill sp-pill-danger sp-mono">DEGRADED SHADOW</span>
                  ) : null}
                </div>
              </div>

              {/* Hydro-Telemetry KPI Grid */}
              <div className="sp-kpi-grid">
                <div className="sp-kpi">
                  <div className="sp-kpi-label">Fill &amp; Storage</div>
                  <div className="sp-kpi-val sp-mono">{selectedState.fill_pct.toFixed(1)}%</div>
                  <div className="sp-kpi-sub sp-mono">
                    {formatNumber(selectedState.storage_m3)} / {formatNumber(selectedSpec.capacity_m3)} m³
                  </div>
                  <div className="sp-bar-track" aria-hidden="true">
                    <div
                      className="sp-bar-fill"
                      style={{
                        width: `${Math.min(100, Math.max(0, selectedState.fill_pct))}%`,
                        background:
                          selectedState.risk_level === "critical"
                            ? "var(--danger, #ef4444)"
                            : selectedState.risk_level === "watch"
                              ? "var(--warn, #f59e0b)"
                              : "var(--accent, #14b8a6)",
                      }}
                    />
                  </div>
                </div>

                <div className="sp-kpi">
                  <div className="sp-kpi-label">Level &amp; Freeboard</div>
                  <div className="sp-kpi-val sp-mono">
                    {selectedState.water_level_m.toFixed(2)} m
                  </div>
                  <div
                    className="sp-kpi-sub sp-mono"
                    style={{
                      color:
                        selectedState.freeboard_m < 0.35
                          ? "var(--danger, #ef4444)"
                          : "var(--muted, #8fa3b8)",
                    }}
                  >
                    FB {selectedState.freeboard_m >= 0 ? "+" : ""}
                    {selectedState.freeboard_m.toFixed(2)} m (Bund {selectedSpec.bund_crest_m.toFixed(2)}m)
                  </div>
                </div>

                <div className="sp-kpi">
                  <div className="sp-kpi-label">Hydraulic Flux (m³/s)</div>
                  <div className="sp-kpi-val sp-mono" style={{ fontSize: "0.9rem" }}>
                    In {selectedState.inflow_m3s.toFixed(2)} · Out{" "}
                    {(selectedState.outflow_sluice_m3s + selectedState.outflow_spill_m3s).toFixed(2)}
                  </div>
                  <div className="sp-kpi-sub sp-mono">
                    Sluice {selectedState.outflow_sluice_m3s.toFixed(3)} (N{selectedState.sluice_notch}/
                    {selectedSpec.sluice_notches}) · Spill {selectedState.outflow_spill_m3s.toFixed(2)}
                  </div>
                </div>

                <div className="sp-kpi">
                  <div className="sp-kpi-label">Bund Fragility (ρ)</div>
                  <div
                    className="sp-kpi-val sp-mono"
                    style={{
                      color:
                        selectedState.bund_fragility_rho >= 0.55
                          ? "var(--danger, #ef4444)"
                          : selectedState.bund_fragility_rho >= 0.35
                            ? "var(--warn, #f59e0b)"
                            : "var(--ok, #10b981)",
                    }}
                  >
                    ρ = {selectedState.bund_fragility_rho.toFixed(2)}
                  </div>
                  <div className="sp-kpi-sub sp-mono">
                    Seepage: {selectedState.seepage_severity.toUpperCase()} · {selectedSpec.downstream_households} hh
                  </div>
                </div>
              </div>

              {/* Sentinel-1C/1D SAR Assimilation Strip */}
              <div className="sp-card-sub" style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                  <span style={{ fontSize: "0.75rem", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                    <Layers size={13} aria-hidden="true" />
                    Sentinel-1C/1D SAR Assimilation (6-Day Pass)
                  </span>
                  <span
                    className={
                      selectedSpec.sar_weed_risk === "high"
                        ? "sp-pill sp-pill-warn sp-mono"
                        : "sp-pill sp-mono"
                    }
                  >
                    ±{Math.round(selectedState.sar_uncertainty_pct)}% · Weed {selectedSpec.sar_weed_risk}
                  </span>
                </div>
                <div className="sp-muted sp-mono" style={{ fontSize: "0.73rem" }}>
                  Last pass: {formatIsoShort(selectedState.sar_last_pass_iso ?? selectedSar?.pass_iso ?? null)}
                  {selectedSar ? ` (${selectedSar.satellite}, VH ${selectedSar.vh_threshold_db.toFixed(1)} dB)` : ""}
                  {" · "}Source: {selectedState.telemetry_source} (trust {(selectedState.trust_score * 100).toFixed(0)}%)
                </div>
              </div>

              {/* 1-Click Ponrajah (1984) Sluice Physics Verifier */}
              <div style={{ display: "flex", flexDirection: "column", gap: "0.55rem" }}>
                <button
                  type="button"
                  className="sp-btn sp-btn-primary"
                  disabled={sluiceLoading}
                  onClick={() => void handleVerifySluicePhysics()}
                >
                  <Droplets size={14} aria-hidden="true" />
                  {sluiceLoading
                    ? "Computing Ponrajah (1984) Proof…"
                    : "Verify Ponrajah 1984 Sluice Physics (300 mm Ditwah)"}
                </button>

                {sluiceError ? (
                  <p role="alert" style={{ margin: 0, fontSize: "0.78rem", color: "var(--danger, #ef4444)" }}>
                    {sluiceError}
                  </p>
                ) : null}

                {sluiceProof && sluiceProof.tank_id === selectedSpec.id ? (
                  <div
                    className="sp-proof-box"
                    data-feasible={sluiceProof.can_sluice_prevent_spill ? "true" : "false"}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                      <span style={{ fontSize: "0.77rem", fontWeight: 700 }}>
                        Ponrajah (1984) Sorowwa Limit · {sluiceProof.sluice_diameter_mm} mm
                      </span>
                      <span
                        className={
                          sluiceProof.can_sluice_prevent_spill
                            ? "sp-pill sp-pill-ok sp-mono"
                            : "sp-pill sp-pill-danger sp-mono"
                        }
                      >
                        {sluiceProof.sluice_drain_pct_of_storm.toFixed(2)}% OF STORM
                      </span>
                    </div>

                    <div className="sp-mono" style={{ fontSize: "0.74rem", display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.35rem" }}>
                      <div>
                        Max 24h Drain: <strong>{formatNumber(sluiceProof.max_sluice_drain_24h_m3)} m³</strong>
                      </div>
                      <div>
                        Storm Inflow: <strong>{formatNumber(sluiceProof.total_storm_inflow_24h_m3)} m³</strong>
                      </div>
                      <div>
                        Q_max Cap: <strong>{sluiceProof.sluice_q_max_m3s.toFixed(3)} m³/s</strong>
                      </div>
                      <div>
                        Storm / Cap: <strong>{sluiceProof.storm_to_capacity_ratio.toFixed(1)}×</strong>
                      </div>
                    </div>

                    <div className="sp-bar-track" aria-hidden="true">
                      <div
                        className="sp-bar-fill"
                        style={{
                          width: `${Math.min(100, Math.max(2, sluiceProof.sluice_drain_pct_of_storm))}%`,
                          background: sluiceProof.can_sluice_prevent_spill
                            ? "var(--ok, #10b981)"
                            : "var(--danger, #ef4444)",
                        }}
                      />
                    </div>

                    <p style={{ margin: 0, fontSize: "0.76rem", lineHeight: 1.45 }}>
                      {sluiceProof.explanation}
                    </p>
                  </div>
                ) : null}
              </div>
            </div>

            {/* Interactive CP-SAT Counterfactual Tester ("Why Not Force Notch X?") */}
            <div className="sp-card" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                <h3 style={{ margin: 0, fontSize: "0.9rem", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                  <Cpu size={15} aria-hidden="true" />
                  CP-SAT Counterfactual: Why Not Force Notch {forceNotch}?
                </h3>
                <span className="sp-pill sp-mono">OR-Tools</span>
              </div>

              <div className="sp-field">
                <label htmlFor={notchInputId}>
                  Hypothetical Forced Sluice Notch for {selectedSpec.name_en} (0 – {selectedSpec.sluice_notches})
                </label>
                <div className="sp-notch-row">
                  <input
                    id={notchInputId}
                    type="range"
                    className="sp-slider"
                    min={0}
                    max={selectedSpec.sluice_notches}
                    step={1}
                    value={forceNotch}
                    onChange={(e) => setForceNotch(Number(e.target.value))}
                  />
                  <span className="sp-pill sp-pill-accent sp-mono">
                    Notch {forceNotch} / {selectedSpec.sluice_notches}
                  </span>
                  <button
                    type="button"
                    className="sp-btn sp-btn-primary sp-btn-sm"
                    disabled={cfLoading}
                    onClick={() => void handleRunCounterfactual(forceNotch)}
                  >
                    {cfLoading ? "Proving…" : "Prove"}
                  </button>
                </div>
              </div>

              {cfError ? (
                <p role="alert" style={{ margin: 0, fontSize: "0.78rem", color: "var(--danger, #ef4444)" }}>
                  {cfError}
                </p>
              ) : null}

              {counterfactual && counterfactual.query_tank_id === selectedSpec.id ? (
                <div
                  className="sp-proof-box"
                  data-feasible={counterfactual.feasible ? "true" : "false"}
                >
                  <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.35rem" }}>
                    <span
                      className={
                        counterfactual.feasible
                          ? "sp-pill sp-pill-ok sp-mono"
                          : "sp-pill sp-pill-danger sp-mono"
                      }
                    >
                      {counterfactual.feasible ? "FEASIBLE" : "INFEASIBLE / BOUND"}
                    </span>
                    <span className="sp-pill sp-mono">{counterfactual.solve_ms.toFixed(1)} ms</span>
                  </div>

                  <div className="sp-mono" style={{ fontSize: "0.74rem" }}>
                    Binding constraint: <strong>{counterfactual.binding_constraint}</strong>
                  </div>

                  <div className="sp-mono" style={{ fontSize: "0.74rem", display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.35rem" }}>
                    <div>
                      Δ Freeboard:{" "}
                      <strong>
                        {counterfactual.delta_freeboard_m >= 0 ? "+" : ""}
                        {counterfactual.delta_freeboard_m.toFixed(3)} m
                      </strong>
                    </div>
                    <div>
                      Δ Yala Deficit:{" "}
                      <strong>
                        {counterfactual.delta_yala_deficit_m3 >= 0 ? "+" : ""}
                        {formatNumber(counterfactual.delta_yala_deficit_m3)} m³
                      </strong>
                    </div>
                    <div>
                      Δ Downstream Stage:{" "}
                      <strong>
                        {counterfactual.delta_downstream_stage_m >= 0 ? "+" : ""}
                        {counterfactual.delta_downstream_stage_m.toFixed(3)} m
                      </strong>
                    </div>
                    <div>
                      Action: <strong>{counterfactual.hypothetical_action}</strong>
                    </div>
                  </div>

                  <p style={{ margin: 0, fontSize: "0.76rem", lineHeight: 1.45 }}>
                    {counterfactual.human_explanation}
                  </p>
                </div>
              ) : opt && opt.counterfactuals.length > 0 ? (
                <div className="sp-card-sub" style={{ fontSize: "0.75rem" }}>
                  <div className="sp-muted" style={{ marginBottom: "0.3rem", fontWeight: 600 }}>
                    Latest solver counterfactual sample:
                  </div>
                  <div className="sp-mono" style={{ marginBottom: "0.2rem" }}>
                    <strong>{opt.counterfactuals[0].binding_constraint}</strong> ({opt.counterfactuals[0].solve_ms.toFixed(1)} ms)
                  </div>
                  <div>{opt.counterfactuals[0].human_explanation}</div>
                </div>
              ) : null}
            </div>
          </aside>
        ) : null}
      </div>

      {/* Bottom Operations Grid: ADK/A2A Negotiation + OR-Tools CP-SAT Schedule & Crew Dispatch */}
      <div className="sp-ops-grid">
        {/* Left: ADK/A2A Govi Samithiya Negotiation Rounds & Recommended Gate Schedule */}
        <section className="sp-card" style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
            <div>
              <h2 style={{ margin: 0, fontSize: "0.96rem", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: "0.45rem" }}>
                <Activity size={16} aria-hidden="true" />
                ADK / A2A Govi Samithiya Negotiation &amp; CP-SAT Schedule
              </h2>
              <p className="sp-muted" style={{ margin: "0.15rem 0 0", fontSize: "0.76rem" }}>
                Bounded 6-agent Maha/Yala bargaining arbitrated under hard OR-Tools hydraulic constraints
              </p>
            </div>
            <button
              type="button"
              className="sp-btn sp-btn-primary sp-btn-sm"
              disabled={busy}
              onClick={() => void onRunNegotiation()}
            >
              <Sparkles size={13} aria-hidden="true" />
              {busy ? "Negotiating…" : "Run A2A Negotiation"}
            </button>
          </div>

          {snapshot.negotiation_rounds.length === 0 ? (
            <div className="sp-card-sub" style={{ fontSize: "0.8rem" }}>
              No A2A negotiation rounds executed yet for this scenario state. Click{" "}
              <strong>Run A2A Negotiation</strong> to convene the 6 Govi Samithiya agents and compute an OR-Tools
              CP-SAT gate &amp; crew dispatch plan.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
              {snapshot.negotiation_rounds.map((round) => (
                <div key={round.round_num} className="sp-round-card">
                  <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
                    <span className="sp-mono" style={{ fontSize: "0.8rem", fontWeight: 700 }}>
                      Round {round.round_num} · {round.a2a_message_count} A2A messages
                    </span>
                    <span className={round.converged ? "sp-pill sp-pill-ok sp-mono" : "sp-pill sp-pill-warn sp-mono"}>
                      {round.converged ? "CONVERGED" : "NEGOTIATING"}
                    </span>
                  </div>
                  <p style={{ margin: 0, fontSize: "0.78rem", lineHeight: 1.45 }}>
                    {round.arbitrator_summary}
                  </p>
                  <div className="sp-bids-grid">
                    {round.bids.map((bid) => {
                      const bSpec = specsById.get(bid.tank_id);
                      const isSel = bid.tank_id === selectedTankId;
                      return (
                        <button
                          key={`${round.round_num}-${bid.tank_id}`}
                          type="button"
                          className="sp-bid-item"
                          data-selected={isSel ? "true" : "false"}
                          onClick={() => onSelectTank(bid.tank_id)}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.3rem" }}>
                            <strong style={{ fontSize: "0.78rem" }}>
                              {bSpec?.name_en.replace(" Wewa", "") ?? bid.tank_id}
                            </strong>
                            <span className="sp-mono" style={{ fontSize: "0.7rem", color: "var(--accent, #2dd4bf)" }}>
                              LKR {bid.marginal_water_value_lkr_m3.toFixed(1)}/m³
                            </span>
                          </div>
                          <div className="sp-mono sp-muted" style={{ fontSize: "0.69rem" }}>
                            Offer: {formatNumber(bid.pre_release_offer_m3)} m³ · Hedge:{" "}
                            {formatNumber(bid.requested_yala_hedge_m3)} m³
                            {bid.veto_flag ? " · VETO" : ""}
                          </div>
                          <div style={{ fontSize: "0.72rem", lineHeight: 1.35, color: "var(--muted, #94a3b8)" }}>
                            {bid.rationale_en}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Recommended Sluice Action Plan Semantic Table */}
          {opt && opt.actions.length > 0 ? (
            <div className="sp-table-wrap">
              <table className="sp-table">
                <caption>
                  OR-Tools CP-SAT Sluice Action Plan ({opt.solver_status} · {opt.solve_ms.toFixed(1)} ms)
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Tank</th>
                    <th scope="col">Notch</th>
                    <th scope="col">Release / Q_max</th>
                    <th scope="col">Advisory Mode</th>
                    <th scope="col">Bethma / OFC</th>
                  </tr>
                </thead>
                <tbody>
                  {opt.actions.map((act) => {
                    const aSpec = specsById.get(act.tank_id);
                    const isSel = act.tank_id === selectedTankId;
                    return (
                      <tr key={act.tank_id} data-selected={isSel ? "true" : "false"}>
                        <td>
                          <button
                            type="button"
                            className="sp-btn sp-btn-sm"
                            style={{ padding: "0.15rem 0.45rem", minBlockSize: "24px" }}
                            onClick={() => onSelectTank(act.tank_id)}
                          >
                            {aSpec?.name_en.replace(" Wewa", "") ?? act.tank_id}
                          </button>
                        </td>
                        <td className="sp-mono">
                          <strong>
                            {act.recommended_notch}/{act.max_notches}
                          </strong>
                        </td>
                        <td className="sp-mono">
                          {act.target_release_m3s.toFixed(3)} / {act.physical_q_max_m3s.toFixed(3)} m³/s
                        </td>
                        <td>
                          <span
                            className={
                              act.advisory_mode === "spill_warning_only"
                                ? "sp-pill sp-pill-warn sp-mono"
                                : act.advisory_mode === "seepage_relief_hold"
                                  ? "sp-pill sp-pill-danger sp-mono"
                                  : "sp-pill sp-pill-accent sp-mono"
                            }
                          >
                            {formatAdvisoryMode(act.advisory_mode)}
                          </span>
                        </td>
                        <td className="sp-mono">
                          {(act.yala_bethma_fraction * 100).toFixed(0)}% · {act.ofc_switch_ha.toFixed(1)} ha
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>

        {/* Right: Yala Bethma Water Saved & Equity Gini + OR-Tools Crew Dispatch Queue */}
        <section style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          {/* Yala Bethma & Equity Gini Card */}
          <div className="sp-card" style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
              <h2 style={{ margin: 0, fontSize: "0.94rem", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                <Scale size={16} aria-hidden="true" />
                Yala Bethma Water Saved &amp; Equity Gini
              </h2>
              {opt ? (
                <span
                  className={
                    opt.ecological_floor_respected
                      ? "sp-pill sp-pill-ok sp-mono"
                      : "sp-pill sp-pill-danger sp-mono"
                  }
                >
                  {opt.ecological_floor_respected ? "12% ECO FLOOR OK" : "ECO FLOOR BREACH"}
                </span>
              ) : null}
            </div>

            {opt ? (
              <>
                <div className="sp-kpi-grid">
                  <div className="sp-kpi">
                    <div className="sp-kpi-label">Cascade Water Saved</div>
                    <div className="sp-kpi-val sp-mono" style={{ color: "var(--ok, #10b981)" }}>
                      {formatNumber(opt.total_water_saved_m3)} m³
                    </div>
                    <div className="sp-kpi-sub">Coordinated Maha→Yala carryover</div>
                  </div>
                  <div className="sp-kpi">
                    <div className="sp-kpi-label">Warning Lead Time</div>
                    <div className="sp-kpi-val sp-mono" style={{ color: "var(--accent, #2dd4bf)" }}>
                      {opt.warning_lead_time_hours.toFixed(1)} hrs
                    </div>
                    <div className="sp-kpi-sub">Downstream evacuation &amp; gate buffer</div>
                  </div>
                </div>

                <div className="sp-card-sub" style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.78rem" }}>
                    <span style={{ fontWeight: 600 }}>Tail-End Yala Equity Gini (Lower is Fairer)</span>
                    <span className="sp-mono" style={{ color: "var(--ok, #10b981)", fontWeight: 700 }}>
                      {opt.yala_equity_gini_before.toFixed(3)} → {opt.yala_equity_gini_after.toFixed(3)}
                      {giniReductionPct > 0 ? ` (−${giniReductionPct.toFixed(0)}%)` : ""}
                    </span>
                  </div>
                  <div className="sp-bar-track" aria-hidden="true">
                    <div
                      className="sp-bar-fill"
                      style={{
                        width: `${Math.min(100, Math.max(4, opt.yala_equity_gini_after * 100))}%`,
                        background: "var(--ok, #10b981)",
                      }}
                    />
                  </div>
                </div>
              </>
            ) : (
              <p className="sp-muted" style={{ margin: 0, fontSize: "0.8rem" }}>
                Run negotiation to compute Yala Bethma carryover volume and Gini equity improvement.
              </p>
            )}
          </div>

          {/* OR-Tools Crew Dispatch Priority Queue */}
          <div className="sp-card" style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.4rem" }}>
              <h2 style={{ margin: 0, fontSize: "0.94rem", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                <Wrench size={16} aria-hidden="true" />
                OR-Tools Crew Dispatch Priority Queue
              </h2>
              <span className="sp-pill sp-mono">
                {opt?.crew_dispatches.length ?? 0} Assigned
              </span>
            </div>

            {opt && opt.crew_dispatches.length > 0 ? (
              <ol className="sp-crew-list">
                {opt.crew_dispatches.map((crew) => {
                  const cSpec = specsById.get(crew.tank_id);
                  const isPiping = crew.task_type === "sandbag_piping";
                  return (
                    <li key={`${crew.crew_id}-${crew.tank_id}`} className="sp-crew-card">
                      <div style={{ display: "flex", flexDirection: "column", gap: "0.2rem" }}>
                        <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", flexWrap: "wrap" }}>
                          <span className="sp-pill sp-pill-accent sp-mono">P{crew.priority_rank}</span>
                          <button
                            type="button"
                            className="sp-btn sp-btn-sm"
                            style={{ padding: "0.12rem 0.45rem", minBlockSize: "24px" }}
                            onClick={() => onSelectTank(crew.tank_id)}
                          >
                            {cSpec?.name_en ?? crew.tank_id}
                          </button>
                          <span className={isPiping ? "sp-pill sp-pill-danger sp-mono" : "sp-pill sp-pill-warn sp-mono"}>
                            {crew.task_type.replace(/_/g, " ")}
                          </span>
                        </div>
                        <div className="sp-muted sp-mono" style={{ fontSize: "0.73rem" }}>
                          Crew {crew.crew_id} · Risk Score {crew.risk_score.toFixed(2)}
                        </div>
                      </div>

                      <div style={{ textAlign: "right", flexShrink: 0 }}>
                        <div className="sp-mono" style={{ fontWeight: 700, fontSize: "0.88rem" }}>
                          ETA {crew.eta_minutes} min
                        </div>
                        <div className="sp-muted sp-mono" style={{ fontSize: "0.72rem", display: "inline-flex", alignItems: "center", gap: "0.25rem" }}>
                          <Users size={11} aria-hidden="true" />
                          {crew.households_protected} hh
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p className="sp-muted" style={{ margin: 0, fontSize: "0.8rem" }}>
                No active sandbagging or spillway field dispatches queued.
              </p>
            )}
          </div>
        </section>
      </div>

      {/* Mandatory Human-in-the-Loop (HITL) Engineer Approval Bar */}
      <section
        className="sp-hitl-bar"
        data-status={opt?.hitl_status ?? "PENDING_HUMAN_APPROVAL"}
        aria-label="Human-in-the-Loop Irrigation Engineer Gate Approval"
      >
        <div style={{ display: "flex", flexDirection: "column", gap: "0.3rem", maxWidth: "56ch" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
            {opt?.hitl_status === "APPROVED" ? (
              <CheckCircle2 size={18} color="var(--ok, #10b981)" aria-hidden="true" />
            ) : (
              <AlertTriangle size={18} color="var(--warn, #f59e0b)" aria-hidden="true" />
            )}
            <strong style={{ fontSize: "0.94rem" }}>
              Human-in-the-Loop (HITL) Gate Schedule Authorization
            </strong>
            <span
              className={
                opt?.hitl_status === "APPROVED"
                  ? "sp-pill sp-pill-ok sp-mono"
                  : opt?.hitl_status === "OVERRIDDEN"
                    ? "sp-pill sp-pill-accent sp-mono"
                    : "sp-pill sp-pill-warn sp-mono"
              }
            >
              {opt?.hitl_status ?? "NO_SCHEDULE_PENDING"}
            </span>
          </div>

          {opt?.hitl_status === "APPROVED" ? (
            <p style={{ margin: 0, fontSize: "0.8rem" }}>
              Authorized &amp; applied by <strong>{opt.approved_by}</strong> at{" "}
              <span className="sp-mono">{formatIsoShort(opt.approved_at_iso)}</span>. All physical sluice caps
              and Kattakaduwa ecological floors verified.
            </p>
          ) : (
            <p className="sp-muted" style={{ margin: 0, fontSize: "0.8rem" }}>
              No autonomous gate actuation is permitted without a signed Irrigation Engineer approval. Review the
              OR-Tools CP-SAT notch plan above before applying to the cascade.
            </p>
          )}
        </div>

        <form className="sp-hitl-form" onSubmit={(e) => void handleHitlSubmit(e)}>
          <div className="sp-field">
            <label htmlFor={engineerInputId}>Authorizing Irrigation Engineer</label>
            <input
              id={engineerInputId}
              type="text"
              className="sp-input"
              autoComplete="name"
              required
              minLength={2}
              maxLength={120}
              value={engineerName}
              onChange={(e) => setEngineerName(e.target.value)}
              style={{ minWidth: "240px" }}
            />
          </div>

          <button
            type="submit"
            className="sp-btn sp-btn-ok"
            disabled={busy || !opt || engineerName.trim().length < 2}
          >
            {opt?.hitl_status === "APPROVED" ? (
              <ShieldCheck size={15} aria-hidden="true" />
            ) : (
              <Gauge size={15} aria-hidden="true" />
            )}
            {opt?.hitl_status === "APPROVED"
              ? "Re-Confirm & Apply Schedule"
              : "Approve & Apply Gate Schedule"}
          </button>
        </form>
      </section>
    </div>
  );
}
