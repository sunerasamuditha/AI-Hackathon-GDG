import { useMemo } from "react";
import { fmtNumber, tankFill, tankName } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { isFlood, type Cascade, type Lang, type PlanMode, type Registry, type RiskCode, type ScenarioPayload, type TankStatic } from "../../lib/types";

const ACTIVE_SPILL_M3S = 0.05;

/** The tank, up to two tanks upstream of it (the larger branch) and up to six downstream, top to bottom. */
export function chainForTank(registry: Registry, tankId: string): string[] {
  const byId = new Map(registry.tanks.map((t) => [t.id, t] as const));
  const up: string[] = [];
  let cur = byId.get(tankId);
  for (let k = 0; k < 2 && cur; k++) {
    const parents = cur.upstream_ids.map((id) => byId.get(id)).filter((x): x is TankStatic => Boolean(x));
    if (!parents.length) break;
    cur = parents.sort((a, b) => b.area_ha - a.area_ha)[0];
    up.unshift(cur.id);
  }
  const down: string[] = [];
  cur = byId.get(tankId);
  for (let k = 0; k < 6 && cur?.downstream_id; k++) {
    if (down.includes(cur.downstream_id) || cur.downstream_id === tankId) break;
    down.push(cur.downstream_id);
    cur = byId.get(cur.downstream_id);
  }
  return [...up, tankId, ...down];
}

/** The longest chain of tanks in a cascade (most tanks), from a headwater tank down to the terminal tank. */
export function chainForCascade(registry: Registry, cascade: Cascade, max = 9): string[] {
  const byId = new Map(registry.tanks.map((t) => [t.id, t] as const));
  const members = new Set(cascade.tank_ids);
  const memo = new Map<string, string[]>();
  const longest = (id: string, depth = 0): string[] => {
    const hit = memo.get(id);
    if (hit) return hit;
    const t = byId.get(id);
    let best: string[] = [];
    if (t && depth < 60) {
      for (const u of t.upstream_ids) {
        if (!members.has(u)) continue;
        const p = longest(u, depth + 1);
        if (p.length > best.length || (p.length === best.length && (byId.get(p[0])?.area_ha ?? 0) > (byId.get(best[0])?.area_ha ?? 0))) best = p;
      }
    }
    const out = [...best, id];
    memo.set(id, out);
    return out;
  };
  const chain = longest(cascade.terminal_id);
  return chain.length > max ? chain.slice(chain.length - max) : chain;
}

interface Props {
  registry: Registry;
  scenario: ScenarioPayload;
  chain: string[];
  idx: number;
  mode: PlanMode;
  lang: Lang;
  selectedId?: string | null;
  onSelect?: (id: string) => void;
}

/**
 * Side view of a chain of tanks: each basin sits at its measured water-surface elevation (Copernicus DEM via
 * Earth Engine), filled to its level at this hour, with water running on to the next tank when it spills.
 */
export function CascadeProfile({ registry, scenario, chain, idx, mode, lang, selectedId, onSelect }: Props) {
  const t = useT();
  const byId = useMemo(() => new Map(registry.tanks.map((x) => [x.id, x] as const)), [registry]);
  const tanks = chain.map((id) => byId.get(id)).filter((x): x is TankStatic => Boolean(x));
  if (tanks.length === 0) return null;
  const flood = scenario.regime === "maha_cyclone";
  const col = 118;
  const width = tanks.length * col + 24;
  const height = 228;
  const D = 46; // basin depth in px
  const elevs = tanks.map((x) => x.elevation_m ?? 0);
  const hi = Math.max(...elevs);
  const lo = Math.min(...elevs);
  const span = Math.max(1, hi - lo);
  const top = (i: number) => 46 + ((hi - elevs[i]) / span) * 66;
  const cx = (i: number) => 12 + i * col + col / 2;
  const halfAt = (frac: number) => 22 + 18 * frac; // basin half-width: 22 px at the bottom, 40 px at full supply

  const ground: string[] = [];
  tanks.forEach((_, i) => {
    const y = top(i) + D;
    ground.push(`${cx(i) - col / 2},${y + 8}`, `${cx(i) - 30},${y}`, `${cx(i) + 30},${y}`, `${cx(i) + col / 2},${y + 8}`);
  });

  return (
    <div className="profile-wrap">
      <svg className="profile" viewBox={`0 0 ${width} ${height}`} style={{ minWidth: Math.min(width, 520) }} role="img" aria-label={t("tank.profile.title")}>
        <polygon className="ground" points={`${ground.join(" ")} ${width},${height} 0,${height}`} />
        {tanks.map((tank, i) => {
          const series = scenario.tanks[tank.id];
          const fill = series ? ((mode === "plan" ? series.fill_plan : series.fill_base)[idx] ?? 0) : 0;
          const code = (series ? ((mode === "plan" ? series.risk_plan : series.risk_base)[idx] ?? 0) : 0) as RiskCode;
          const spill = series && isFlood(series) ? ((mode === "plan" ? series.spill_plan : series.spill_base)[idx] ?? 0) : 0;
          const y0 = top(i);
          const yb = y0 + D;
          const x = cx(i);
          // Depth from storage: a trapezoid basin holds about depth², so the level is the square root of fill
          const frac = Math.max(0, fill) / 100;
          const depthFrac = Math.sqrt(Math.min(1, frac));
          const above = Math.max(0, Math.min(0.3, frac - 1)) / 0.3; // share of freeboard used above full supply
          const yw = frac <= 1 ? yb - D * depthFrac : y0 - 12 * above;
          const wTop = frac <= 1 ? halfAt(depthFrac) : halfAt(1) + 3 * above;
          const water = `${x - 22},${yb} ${x + 22},${yb} ${x + wTop},${yw} ${x - wTop},${yw}`;
          const basin = `${x - 22},${yb} ${x + 22},${yb} ${x + 40},${y0 - 12} ${x - 40},${y0 - 12}`;
          const sel = tank.id === selectedId;
          const next = i < tanks.length - 1 ? i + 1 : -1;
          return (
            <g key={tank.id} style={{ cursor: onSelect ? "pointer" : undefined }} onClick={() => onSelect?.(tank.id)}>
              <polygon points={basin} fill="var(--surface-solid)" opacity={0.65} className={sel ? "sel" : undefined} stroke={sel ? undefined : "var(--line)"} />
              <polygon points={water} fill={code >= 2 ? tankFill(code, scenario.regime) : "var(--rain)"} opacity={0.85} />
              <line className="crest" x1={x - 40} x2={x + 40} y1={y0} y2={y0} />
              <polygon className="bund" points={`${x + 40},${y0 - 12} ${x + 50},${y0 - 12} ${x + 58},${yb + 4} ${x + 26},${yb + 4}`} />
              <circle cx={x - 34} cy={y0 - 24} r={4.5} fill={tankFill(code, scenario.regime)} />
              <text x={x - 26} y={y0 - 20} fontWeight={700}>
                {fmtNumber(fill, lang)}%
              </text>
              <text x={x} y={yb + 22} textAnchor="middle" fontWeight={sel ? 750 : 600}>
                {truncate(tankName(tank, lang), 15)}
              </text>
              <text x={x} y={yb + 36} textAnchor="middle" className="muted" style={{ fill: "var(--muted)" }}>
                {fmtNumber(tank.elevation_m, lang)} m
              </text>
              {next >= 0 && (
                <path
                  className={`flow${flood && spill > ACTIVE_SPILL_M3S ? "" : " idle"}`}
                  d={`M ${x + 50} ${y0 - 6} C ${x + 70} ${y0 - 6}, ${cx(next) - 64} ${top(next) - 14}, ${cx(next) - 42} ${top(next) - 4}`}
                />
              )}
            </g>
          );
        })}
        {tanks[tanks.length - 1].downstream_id === null && (
          <text x={width - 6} y={top(tanks.length - 1) + D + 52} textAnchor="end" style={{ fill: "var(--muted)" }}>
            → {t("tank.profile.river")}
          </text>
        )}
      </svg>
    </div>
  );
}

function truncate(s: string, n: number): string {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}
