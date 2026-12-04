import React, { useMemo, useState } from "react";
import { Pause, Play, Radio, Waves } from "lucide-react";
import type {
  AlertLang,
  CascadeSnapshot,
  RiskLevel,
  SarObservation,
  TankDynamicState,
  TankId,
  TankStaticSpec,
} from "../lib/types";

export interface Cascade2DGraphProps {
  snapshot: CascadeSnapshot;
  lang: AlertLang;
  selectedTankId: TankId;
  onSelectTank: (tankId: TankId) => void;
}

interface NodeLayout {
  id: TankId;
  x: number;
  y: number;
  elevAsl: number;
  labelSide: "above" | "below";
}

/**
 * Deterministic SE -> NW hydraulic terrace coordinates across viewBox 0 0 1040 500.
 * Mirrors Thirappane cascade elevation drop from Badugama (118.0 m ASL) down to Thirappane (99.4 m ASL).
 */
const NODE_LAYOUTS: readonly NodeLayout[] = [
  { id: "badugama", x: 108, y: 122, elevAsl: 118.0, labelSide: "below" },
  { id: "vendarankulama", x: 266, y: 186, elevAsl: 111.5, labelSide: "below" },
  { id: "bulankulama", x: 432, y: 146, elevAsl: 108.3, labelSide: "below" },
  { id: "meegassegama", x: 608, y: 232, elevAsl: 105.1, labelSide: "below" },
  { id: "alisthana", x: 764, y: 174, elevAsl: 101.9, labelSide: "below" },
  { id: "thirappane", x: 922, y: 274, elevAsl: 99.4, labelSide: "below" },
];

const LAYOUT_BY_ID: Record<TankId, NodeLayout> = {
  badugama: NODE_LAYOUTS[0],
  vendarankulama: NODE_LAYOUTS[1],
  bulankulama: NODE_LAYOUTS[2],
  meegassegama: NODE_LAYOUTS[3],
  alisthana: NODE_LAYOUTS[4],
  thirappane: NODE_LAYOUTS[5],
};

function tankNameForLang(spec: TankStaticSpec, lang: AlertLang): string {
  if (lang === "si") return spec.name_si;
  if (lang === "ta") return spec.name_ta;
  return spec.name_en;
}

function riskStrokeColor(risk: RiskLevel): string {
  switch (risk) {
    case "critical":
      return "var(--danger, #ef4444)";
    case "warning":
      return "#ea580c";
    case "watch":
      return "var(--warn, #f59e0b)";
    case "nominal":
    default:
      return "var(--ok, #10b981)";
  }
}

function riskFillTint(risk: RiskLevel): string {
  switch (risk) {
    case "critical":
      return "rgba(239, 68, 68, 0.34)";
    case "warning":
      return "rgba(234, 88, 12, 0.30)";
    case "watch":
      return "rgba(245, 158, 11, 0.28)";
    case "nominal":
    default:
      return "rgba(20, 184, 166, 0.28)";
  }
}

/** Deterministic node radius scaled cleanly by sqrt(FSL area ha): 2.5 ha -> 28 px, 68 ha -> 56 px. */
function tankRadiusPx(fslAreaHa: number): number {
  const scaled = 18 + Math.sqrt(Math.max(1, fslAreaHa)) * 4.65;
  return Math.round(Math.max(26, Math.min(58, scaled)));
}

/** Deterministic organic Sri Lankan wewa polygon (curved earthen bund on downstream right edge). */
function buildWewaPolygonPath(cx: number, cy: number, r: number): string {
  const rx = r * 1.06;
  const ry = r * 0.86;
  const pts: [number, number][] = [
    [cx - rx * 0.92, cy - ry * 0.22],
    [cx - rx * 0.58, cy - ry * 0.82],
    [cx + rx * 0.18, cy - ry * 0.92],
    [cx + rx * 0.86, cy - ry * 0.56],
    [cx + rx * 0.98, cy + ry * 0.04],
    [cx + rx * 0.80, cy + ry * 0.64],
    [cx + rx * 0.12, cy + ry * 0.88],
    [cx - rx * 0.64, cy + ry * 0.74],
    [cx - rx * 0.96, cy + ry * 0.26],
  ];
  const segments: string[] = [];
  for (let i = 0; i < pts.length; i++) {
    const curr = pts[i];
    const next = pts[(i + 1) % pts.length];
    const mx = (curr[0] + next[0]) / 2;
    const my = (curr[1] + next[1]) / 2;
    if (i === 0) {
      const prev = pts[pts.length - 1];
      segments.push(`M ${((prev[0] + curr[0]) / 2).toFixed(1)} ${((prev[1] + curr[1]) / 2).toFixed(1)}`);
    }
    segments.push(`Q ${curr[0].toFixed(1)} ${curr[1].toFixed(1)} ${mx.toFixed(1)} ${my.toFixed(1)}`);
  }
  return `${segments.join(" ")} Z`;
}

/** Compute upstream & downstream cascade chain sets for the selected tank. */
function computeCascadeChains(
  specsById: Map<TankId, TankStaticSpec>,
  selectedId: TankId
): { upstream: Set<TankId>; downstream: Set<TankId> } {
  const upstream = new Set<TankId>();
  const downstream = new Set<TankId>();

  const walkUp = (tid: TankId): void => {
    const spec = specsById.get(tid);
    if (!spec) return;
    for (const uid of spec.upstream_ids) {
      if (!upstream.has(uid)) {
        upstream.add(uid);
        walkUp(uid);
      }
    }
  };
  walkUp(selectedId);

  let cur = specsById.get(selectedId)?.downstream_id ?? null;
  while (cur !== null && !downstream.has(cur)) {
    downstream.add(cur);
    cur = specsById.get(cur)?.downstream_id ?? null;
  }

  return { upstream, downstream };
}

export function Cascade2DGraph({
  snapshot,
  lang,
  selectedTankId,
  onSelectTank,
}: Cascade2DGraphProps): React.JSX.Element {
  const [motionPaused, setMotionPaused] = useState(false);

  const specsById = useMemo(() => {
    const map = new Map<TankId, TankStaticSpec>();
    for (const s of snapshot.tanks_static) {
      map.set(s.id, s);
    }
    return map;
  }, [snapshot.tanks_static]);

  const statesById = useMemo(() => {
    const map = new Map<TankId, TankDynamicState>();
    for (const st of snapshot.tanks_state) {
      map.set(st.tank_id, st);
    }
    return map;
  }, [snapshot.tanks_state]);

  const latestSarById = useMemo(() => {
    const map = new Map<TankId, SarObservation>();
    for (const obs of snapshot.sar_observations) {
      const prev = map.get(obs.tank_id);
      if (!prev || obs.pass_iso > prev.pass_iso) {
        map.set(obs.tank_id, obs);
      }
    }
    return map;
  }, [snapshot.sar_observations]);

  const { upstream: upstreamSet, downstream: downstreamSet } = useMemo(
    () => computeCascadeChains(specsById, selectedTankId),
    [specsById, selectedTankId]
  );

  const latestRound =
    snapshot.negotiation_rounds.length > 0
      ? snapshot.negotiation_rounds[snapshot.negotiation_rounds.length - 1]
      : null;

  const bidsByTank = useMemo(() => {
    const map = new Map<TankId, { offer: number; veto: boolean }>();
    if (!latestRound) return map;
    for (const bid of latestRound.bids) {
      map.set(bid.tank_id, { offer: bid.pre_release_offer_m3, veto: bid.veto_flag });
    }
    return map;
  }, [latestRound]);

  const edges = useMemo(() => {
    const list: Array<{
      from: TankId;
      to: TankId;
      fromNode: NodeLayout;
      toNode: NodeLayout;
      fromSpec: TankStaticSpec;
      fromState: TankDynamicState;
    }> = [];
    for (const spec of snapshot.tanks_static) {
      if (!spec.downstream_id) continue;
      const fromNode = LAYOUT_BY_ID[spec.id];
      const toNode = LAYOUT_BY_ID[spec.downstream_id];
      const fromState = statesById.get(spec.id);
      if (fromNode && toNode && fromState) {
        list.push({
          from: spec.id,
          to: spec.downstream_id,
          fromNode,
          toNode,
          fromSpec: spec,
          fromState,
        });
      }
    }
    return list;
  }, [snapshot.tanks_static, statesById]);

  const selectedSpec = specsById.get(selectedTankId);
  const selectedState = statesById.get(selectedTankId);
  const hasA2a = snapshot.negotiation_rounds.length > 0;

  return (
    <section className="sp-card sp-stage-card" aria-label="2D Thirappane Cascade Hydro-Topology Map">
      <div className="sp-stage-head">
        <div>
          <h2 className="sp-stage-title">
            <Waves size={17} aria-hidden="true" />
            Thirappane 6-Tank Ellanga Hydro-Topology
          </h2>
          <p className="sp-muted" style={{ margin: "0.18rem 0 0", fontSize: "0.77rem" }}>
            IWMI RR-48 SE→NW gravity cascade · Click any wewa to inspect upstream/downstream chain &amp; physics
          </p>
        </div>

        <div className="sp-toolbar-group">
          {hasA2a && latestRound ? (
            <span className="sp-pill sp-pill-accent sp-mono">
              <Radio size={12} aria-hidden="true" />
              A2A Round {latestRound.round_num} · {latestRound.a2a_message_count} msgs
            </span>
          ) : null}
          <button
            type="button"
            className="sp-btn sp-btn-sm"
            onClick={() => setMotionPaused((prev) => !prev)}
          >
            {motionPaused ? <Play size={13} aria-hidden="true" /> : <Pause size={13} aria-hidden="true" />}
            {motionPaused ? "Resume motion" : "Pause motion"}
          </button>
        </div>
      </div>

      <figure style={{ margin: 0 }}>
        <div className={`sp-svg-wrap ${motionPaused ? "" : "sp-anim-active"}`}>
          <svg
            className="sp-svg-canvas"
            viewBox="0 0 1040 500"
            role="group"
            aria-label="Interactive Thirappane 6-tank cascade hydro-topology diagram"
          >
            <defs>
              <linearGradient id="sp-contour-grad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="rgba(180, 118, 67, 0.14)" />
                <stop offset="52%" stopColor="rgba(92, 124, 71, 0.08)" />
                <stop offset="100%" stopColor="rgba(20, 184, 166, 0.14)" />
              </linearGradient>

              <marker
                id="sp-arrow-normal"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="5.5"
                markerHeight="5.5"
                orient="auto-start-reverse"
              >
                <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="var(--accent, #14b8a6)" />
              </marker>
              <marker
                id="sp-arrow-spill"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="#f97316" />
              </marker>
              <marker
                id="sp-arrow-crit"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto-start-reverse"
              >
                <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="var(--danger, #ef4444)" />
              </marker>

              {NODE_LAYOUTS.map((node) => {
                const spec = specsById.get(node.id);
                const r = tankRadiusPx(spec?.fsl_area_ha ?? 10);
                return (
                  <clipPath key={`clip-${node.id}`} id={`sp-wewa-clip-${node.id}`}>
                    <path d={buildWewaPolygonPath(node.x, node.y, r)} />
                  </clipPath>
                );
              })}
            </defs>

            {/* Subtle Topographic Contour Bands (SE highland 118m -> NW valley 99m) */}
            <rect x="0" y="0" width="1040" height="500" fill="url(#sp-contour-grad)" />
            <g opacity="0.22" stroke="var(--muted, #64748b)" fill="none" strokeDasharray="4 6">
              <path d="M 18 35 C 185 20, 225 180, 175 465" strokeWidth="1" />
              <path d="M 215 15 C 345 95, 390 250, 352 480" strokeWidth="1" />
              <path d="M 418 12 C 535 120, 560 280, 540 485" strokeWidth="1" />
              <path d="M 640 12 C 745 130, 770 290, 755 488" strokeWidth="1" />
            </g>

            {/* Elevation & Compass Cartography Chrome */}
            <g className="sp-mono" fontSize="10" fill="var(--muted, #8fa3b8)" opacity="0.82">
              <text x="20" y="24">HEADWATER RIDGE · ~118 m ASL (SE)</text>
              <text x="1020" y="24" textAnchor="end">COLLECTOR BASIN · ~99 m ASL (NW)</text>
              <text x="20" y="486">Scale: Node area ∝ √(FSL ha) · 2.5 ha → 68.0 ha</text>
              <text x="1020" y="486" textAnchor="end">EPSG:32644 · Thirappane Cascade</text>
            </g>

            {/* A2A Negotiation Arcs (visible whenever negotiation_rounds.length > 0) */}
            {hasA2a && latestRound ? (
              <g aria-hidden="true">
                <rect
                  x="336"
                  y="24"
                  width="368"
                  height="28"
                  rx="14"
                  fill="rgba(20, 184, 166, 0.14)"
                  stroke="var(--accent, #14b8a6)"
                  strokeWidth="1.2"
                />
                <text
                  x="520"
                  y="42"
                  textAnchor="middle"
                  fontSize="11"
                  fontWeight="700"
                  fill="var(--accent, #2dd4bf)"
                  className="sp-mono"
                >
                  A2A Govi Samithiya Arbitrator · R{latestRound.round_num} (
                  {latestRound.converged ? "CONVERGED" : "ACTIVE"})
                </text>

                {NODE_LAYOUTS.map((node, idx) => {
                  const bidInfo = bidsByTank.get(node.id);
                  const isVeto = bidInfo?.veto ?? false;
                  const hasOffer = (bidInfo?.offer ?? 0) > 0;
                  const arcColor = isVeto
                    ? "var(--danger, #ef4444)"
                    : hasOffer
                      ? "#38bdf8"
                      : "var(--accent, #14b8a6)";
                  const ctrlX = (node.x + 520) / 2;
                  const ctrlY = Math.min(node.y, 52) - (26 + (idx % 3) * 10);
                  const startY = node.y - tankRadiusPx(specsById.get(node.id)?.fsl_area_ha ?? 10) - 8;
                  const targetX = 410 + idx * 44;
                  const d = `M ${node.x} ${startY} Q ${ctrlX.toFixed(1)} ${ctrlY.toFixed(1)} ${targetX} 52`;
                  return (
                    <g key={`a2a-${node.id}`}>
                      <path
                        d={d}
                        fill="none"
                        stroke={arcColor}
                        strokeWidth={node.id === selectedTankId ? 2.4 : 1.4}
                        strokeOpacity={node.id === selectedTankId ? 0.92 : 0.45}
                        strokeDasharray="6 6"
                        className="sp-a2a-arc"
                      />
                    </g>
                  );
                })}
              </g>
            ) : null}

            {/* Animated Hydraulic Cascade Flow Connectors */}
            {edges.map(({ from, to, fromNode, toNode, fromSpec, fromState }) => {
              const rFrom = tankRadiusPx(fromSpec.fsl_area_ha);
              const rTo = tankRadiusPx(specsById.get(to)?.fsl_area_ha ?? 12);
              const dx = toNode.x - fromNode.x;
              const dy = toNode.y - fromNode.y;
              const dist = Math.hypot(dx, dy) || 1;
              const ux = dx / dist;
              const uy = dy / dist;

              const sx = fromNode.x + ux * (rFrom + 6);
              const sy = fromNode.y + uy * (rFrom + 6);
              const ex = toNode.x - ux * (rTo + 10);
              const ey = toNode.y - uy * (rTo + 10);

              const mx = (sx + ex) / 2;
              const my = (sy + ey) / 2;
              // Deterministic gentle hydraulic curve offset
              const cx = mx;
              const cy = my + (dy >= 0 ? -24 : 24);

              const totalOutflow = fromState.outflow_sluice_m3s + fromState.outflow_spill_m3s;
              const isSpilling = fromState.outflow_spill_m3s > 0.05;
              const isCriticalSpill = fromState.outflow_spill_m3s > 1.5 || fromState.risk_level === "critical";

              const inChain =
                (from === selectedTankId && downstreamSet.has(to)) ||
                (upstreamSet.has(from) && (to === selectedTankId || upstreamSet.has(to))) ||
                (downstreamSet.has(from) && downstreamSet.has(to));

              const strokeW = Math.max(2.2, Math.min(10.5, 2.2 + Math.log1p(totalOutflow * 4.5) * 3.1));
              const channelColor = isCriticalSpill
                ? "var(--danger, #ef4444)"
                : isSpilling
                  ? "#f97316"
                  : "var(--accent, #14b8a6)";
              const markerEnd = isCriticalSpill
                ? "url(#sp-arrow-crit)"
                : isSpilling
                  ? "url(#sp-arrow-spill)"
                  : "url(#sp-arrow-normal)";

              const pathD = `M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`;
              // Midpoint of quadratic Bezier at t=0.5
              const labelX = 0.25 * sx + 0.5 * cx + 0.25 * ex;
              const labelY = 0.25 * sy + 0.5 * cy + 0.25 * ey;

              return (
                <g key={`edge-${from}-${to}`} opacity={inChain ? 1 : 0.62}>
                  {/* Base channel trough */}
                  <path
                    d={pathD}
                    fill="none"
                    stroke={channelColor}
                    strokeOpacity={inChain ? 0.34 : 0.18}
                    strokeWidth={strokeW + 4}
                    strokeLinecap="round"
                  />
                  {/* Animated flow vector */}
                  <path
                    d={pathD}
                    fill="none"
                    stroke={channelColor}
                    strokeWidth={strokeW}
                    strokeLinecap="round"
                    strokeDasharray={totalOutflow > 0.005 ? "10 8" : "3 8"}
                    markerEnd={markerEnd}
                    className={
                      totalOutflow > 0.5 ? "sp-flow-line-fast" : totalOutflow > 0.005 ? "sp-flow-line" : ""
                    }
                  />
                  {/* Flow magnitude pill */}
                  <g transform={`translate(${labelX.toFixed(1)}, ${(labelY - 12).toFixed(1)})`}>
                    <rect
                      x="-38"
                      y="-10"
                      width="76"
                      height="19"
                      rx="9.5"
                      fill="var(--surface, #0f1722)"
                      stroke={channelColor}
                      strokeOpacity="0.65"
                      strokeWidth="1"
                    />
                    <text
                      x="0"
                      y="3"
                      textAnchor="middle"
                      fontSize="9.5"
                      fontWeight="700"
                      fill="var(--text, #e5edf4)"
                      className="sp-mono"
                    >
                      {totalOutflow.toFixed(2)} m³/s
                    </text>
                  </g>
                  {isSpilling ? (
                    <text
                      x={labelX}
                      y={labelY + 14}
                      textAnchor="middle"
                      fontSize="8.5"
                      fontWeight="700"
                      fill={isCriticalSpill ? "var(--danger, #ef4444)" : "#fb923c"}
                      className="sp-mono"
                    >
                      WANA SPILL
                    </text>
                  ) : null}
                </g>
              );
            })}

            {/* 6 Interactive Tank Nodes */}
            {NODE_LAYOUTS.map((node) => {
              const spec = specsById.get(node.id);
              const state = statesById.get(node.id);
              if (!spec || !state) return null;

              const sarObs = latestSarById.get(node.id);
              const r = tankRadiusPx(spec.fsl_area_ha);
              const isSelected = node.id === selectedTankId;
              const isUpstream = upstreamSet.has(node.id);
              const isDownstream = downstreamSet.has(node.id);
              const inChain = isSelected || isUpstream || isDownstream;

              const riskColor = riskStrokeColor(state.risk_level);
              const fillClamp = Math.max(0, Math.min(100, state.fill_pct));
              const ringRadius = r + 7;
              const ringCirc = 2 * Math.PI * ringRadius;
              const ringDashOffset = ringCirc * (1 - fillClamp / 100);

              // Water level clip rectangle inside tank polygon
              const polyTop = node.y - r * 0.92;
              const polyHeight = r * 1.84;
              const waterTopY = polyTop + polyHeight * (1 - fillClamp / 100);

              const showWeedTag =
                spec.sar_weed_risk === "high" ||
                (spec.sar_weed_risk === "moderate" && spec.fsl_area_ha <= 15) ||
                Boolean(sarObs?.weed_interference_flag);
              const isSeepageHot = state.bund_fragility_rho >= 0.55;
              const displayName = tankNameForLang(spec, lang);
              const freeboardStr = `${state.freeboard_m >= 0 ? "+" : ""}${state.freeboard_m.toFixed(2)} m`;
              const wewaPath = buildWewaPolygonPath(node.x, node.y, r);

              const ariaSummary = `${spec.name_en}, ${spec.fsl_area_ha} hectares, ${state.fill_pct.toFixed(0)}% full, freeboard ${freeboardStr}, risk ${state.risk_level}${state.degraded_mode ? ", degraded shadow mode" : ""}`;

              return (
                <g
                  key={node.id}
                  className="sp-tank-node"
                  role="button"
                  tabIndex={0}
                  aria-pressed={isSelected}
                  aria-label={ariaSummary}
                  opacity={inChain ? 1 : 0.78}
                  onClick={() => onSelectTank(node.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      onSelectTank(node.id);
                    } else if (e.key === " ") {
                      e.preventDefault();
                    }
                  }}
                  onKeyUp={(e) => {
                    if (e.key === " ") {
                      onSelectTank(node.id);
                    }
                  }}
                >
                  {/* Keyboard focus ring */}
                  <circle
                    className="sp-tank-focus-ring"
                    cx={node.x}
                    cy={node.y}
                    r={ringRadius + 10}
                    fill="none"
                    stroke="var(--accent, #14b8a6)"
                    strokeWidth="2.5"
                    strokeDasharray="4 3"
                    opacity={0}
                  />

                  {/* Selected / Upstream / Downstream chain aura */}
                  {isSelected ? (
                    <circle
                      cx={node.x}
                      cy={node.y}
                      r={ringRadius + 6}
                      fill="none"
                      stroke="var(--accent, #14b8a6)"
                      strokeWidth="2.5"
                    />
                  ) : isUpstream ? (
                    <circle
                      cx={node.x}
                      cy={node.y}
                      r={ringRadius + 5}
                      fill="none"
                      stroke="#38bdf8"
                      strokeWidth="1.6"
                      strokeDasharray="5 3"
                      opacity="0.85"
                    />
                  ) : isDownstream ? (
                    <circle
                      cx={node.x}
                      cy={node.y}
                      r={ringRadius + 5}
                      fill="none"
                      stroke="#f59e0b"
                      strokeWidth="1.6"
                      strokeDasharray="5 3"
                      opacity="0.85"
                    />
                  ) : null}

                  {/* Critical risk pulsing ring */}
                  {state.risk_level === "critical" ? (
                    <circle
                      cx={node.x}
                      cy={node.y}
                      r={ringRadius + 3}
                      fill="none"
                      stroke="var(--danger, #ef4444)"
                      strokeWidth="2.5"
                      className="sp-critical-pulse"
                    />
                  ) : null}

                  {/* Background fill-level track ring */}
                  <circle
                    cx={node.x}
                    cy={node.y}
                    r={ringRadius}
                    fill="none"
                    stroke="var(--border, #243342)"
                    strokeWidth="3.5"
                  />

                  {/* Live animated water-fill level ring */}
                  <circle
                    cx={node.x}
                    cy={node.y}
                    r={ringRadius}
                    fill="none"
                    stroke={riskColor}
                    strokeWidth="3.8"
                    strokeLinecap="round"
                    strokeDasharray={ringCirc.toFixed(1)}
                    strokeDashoffset={ringDashOffset.toFixed(1)}
                    transform={`rotate(-90 ${node.x} ${node.y})`}
                    style={{ transition: "stroke-dashoffset 0.35s ease, stroke 0.25s ease" }}
                  />

                  {/* Dry tank saucer backdrop */}
                  <path
                    d={wewaPath}
                    fill="var(--surface, #101820)"
                    stroke="var(--border, #334155)"
                    strokeWidth="1.5"
                  />

                  {/* Clipped dynamic water body fill */}
                  <g clipPath={`url(#sp-wewa-clip-${node.id})`}>
                    <rect
                      x={node.x - r * 1.2}
                      y={waterTopY}
                      width={r * 2.4}
                      height={polyHeight + 12}
                      fill={riskFillTint(state.risk_level)}
                    />
                    <line
                      x1={node.x - r * 1.1}
                      y1={waterTopY}
                      x2={node.x + r * 1.1}
                      y2={waterTopY}
                      stroke={riskColor}
                      strokeWidth="1.8"
                      strokeOpacity="0.9"
                    />
                  </g>

                  {/* Earthen bund (wew bemma) reinforcement arc on downstream right side */}
                  <path
                    d={`M ${(node.x + r * 0.72).toFixed(1)} ${(node.y - r * 0.62).toFixed(1)} Q ${(node.x + r * 1.12).toFixed(1)} ${node.y.toFixed(1)} ${(node.x + r * 0.68).toFixed(1)} ${(node.y + r * 0.64).toFixed(1)}`}
                    fill="none"
                    stroke={isSeepageHot ? "var(--danger, #ef4444)" : "#b47643"}
                    strokeWidth={spec.has_gated_spillway ? 4.5 : 3.2}
                    strokeLinecap="round"
                  />

                  {/* Inner telemetry readout */}
                  <text
                    x={node.x}
                    y={node.y - 3}
                    textAnchor="middle"
                    fontSize={r >= 42 ? "14" : "11.5"}
                    fontWeight="800"
                    fill="var(--text, #f8fafc)"
                    className="sp-mono"
                  >
                    {state.fill_pct.toFixed(0)}%
                  </text>
                  <text
                    x={node.x}
                    y={node.y + 11}
                    textAnchor="middle"
                    fontSize="9.5"
                    fontWeight="700"
                    fill={state.freeboard_m < 0.35 ? "var(--danger, #fca5a5)" : "var(--muted, #cbd5e1)"}
                    className="sp-mono"
                  >
                    {freeboardStr}
                  </text>

                  {/* Top status badges above node: DEGRADED SHADOW / SEEPAGE / GATED */}
                  {state.degraded_mode ? (
                    <g transform={`translate(${node.x}, ${node.y - ringRadius - 17})`}>
                      <rect
                        x="-54"
                        y="-10"
                        width="108"
                        height="17"
                        rx="4"
                        fill="rgba(239, 68, 68, 0.92)"
                      />
                      <text
                        x="0"
                        y="2"
                        textAnchor="middle"
                        fontSize="8.5"
                        fontWeight="800"
                        fill="#ffffff"
                        className="sp-mono"
                      >
                        DEGRADED SHADOW
                      </text>
                    </g>
                  ) : isSeepageHot ? (
                    <g transform={`translate(${node.x}, ${node.y - ringRadius - 16})`}>
                      <rect
                        x="-42"
                        y="-9"
                        width="84"
                        height="16"
                        rx="4"
                        fill="rgba(234, 88, 12, 0.9)"
                      />
                      <text
                        x="0"
                        y="2"
                        textAnchor="middle"
                        fontSize="8.5"
                        fontWeight="800"
                        fill="#ffffff"
                        className="sp-mono"
                      >
                        SEEP ρ={state.bund_fragility_rho.toFixed(2)}
                      </text>
                    </g>
                  ) : spec.has_gated_spillway ? (
                    <g transform={`translate(${node.x}, ${node.y - ringRadius - 16})`}>
                      <rect
                        x="-44"
                        y="-9"
                        width="88"
                        height="16"
                        rx="4"
                        fill="rgba(20, 184, 166, 0.24)"
                        stroke="var(--accent, #14b8a6)"
                        strokeWidth="1"
                      />
                      <text
                        x="0"
                        y="2"
                        textAnchor="middle"
                        fontSize="8.5"
                        fontWeight="700"
                        fill="var(--accent, #2dd4bf)"
                        className="sp-mono"
                      >
                        GATED COLLECTOR
                      </text>
                    </g>
                  ) : null}

                  {/* Bottom Nameplate + Area + SAR Uncertainty + Aquatic Weed Tag */}
                  <g transform={`translate(${node.x}, ${node.y + ringRadius + 16})`}>
                    <text
                      x="0"
                      y="0"
                      textAnchor="middle"
                      fontSize="11.5"
                      fontWeight="700"
                      fill="var(--text, #e5edf4)"
                      lang={lang}
                    >
                      {displayName}
                    </text>
                    {lang !== "en" ? (
                      <text
                        x="0"
                        y="13"
                        textAnchor="middle"
                        fontSize="9"
                        fill="var(--muted, #94a3b8)"
                      >
                        {spec.name_en}
                      </text>
                    ) : null}

                    <text
                      x="0"
                      y={lang !== "en" ? "26" : "14"}
                      textAnchor="middle"
                      fontSize="9"
                      fill="var(--muted, #94a3b8)"
                      className="sp-mono"
                    >
                      {spec.fsl_area_ha.toFixed(1)} ha · {node.elevAsl.toFixed(1)}m ASL
                    </text>

                    {/* SAR ±XX% & Aquatic Weed Pill */}
                    <g transform={`translate(0, ${lang !== "en" ? 39 : 27})`}>
                      <rect
                        x={showWeedTag ? "-59" : "-36"}
                        y="-9"
                        width={showWeedTag ? "118" : "72"}
                        height="16"
                        rx="8"
                        fill={showWeedTag ? "rgba(245, 158, 11, 0.16)" : "rgba(148, 163, 184, 0.14)"}
                        stroke={showWeedTag ? "rgba(245, 158, 11, 0.55)" : "rgba(148, 163, 184, 0.35)"}
                        strokeWidth="0.9"
                      />
                      <text
                        x="0"
                        y="2"
                        textAnchor="middle"
                        fontSize="8.3"
                        fontWeight="700"
                        fill={showWeedTag ? "var(--warn, #fbbf24)" : "var(--muted, #cbd5e1)"}
                        className="sp-mono"
                      >
                        {showWeedTag
                          ? `SAR ±${Math.round(state.sar_uncertainty_pct)}% · WEED`
                          : `SAR ±${Math.round(state.sar_uncertainty_pct)}%`}
                      </text>
                    </g>
                  </g>
                </g>
              );
            })}
          </svg>
        </div>

        <figcaption className="sp-legend-row" style={{ marginTop: "0.55rem" }}>
          <div className="sp-legend-items">
            <span className="sp-legend-swatch">
              <span className="sp-swatch-dot" style={{ background: "var(--ok, #10b981)" }} />
              Nominal
            </span>
            <span className="sp-legend-swatch">
              <span className="sp-swatch-dot" style={{ background: "var(--warn, #f59e0b)" }} />
              Watch
            </span>
            <span className="sp-legend-swatch">
              <span className="sp-swatch-dot" style={{ background: "#ea580c" }} />
              Warning
            </span>
            <span className="sp-legend-swatch">
              <span className="sp-swatch-dot" style={{ background: "var(--danger, #ef4444)" }} />
              Critical
            </span>
            <span className="sp-legend-swatch">
              <span className="sp-swatch-dot" style={{ background: "#38bdf8" }} />
              Upstream Feeder
            </span>
            <span className="sp-legend-swatch">
              <span className="sp-swatch-dot" style={{ background: "#f59e0b" }} />
              Downstream Impact
            </span>
          </div>

          {selectedSpec && selectedState ? (
            <span className="sp-mono" style={{ fontSize: "0.73rem" }}>
              Selected: <strong>{selectedSpec.name_en}</strong> ({upstreamSet.size} upstream ·{" "}
              {downstreamSet.size} downstream)
            </span>
          ) : null}
        </figcaption>
      </figure>
    </section>
  );
}
