import { useMemo } from "react";
import { isFlood, type PlanMode, type Registry, type RiskCode, type ScenarioPayload, type TankStatic } from "../../lib/types";

export interface ScenarioView {
  idx: number;
  time: string;
  risk: Record<string, RiskCode>;
  fill: Record<string, number>;
  /** Spill leaving each tank at this step (m³/s; flood scenarios only). */
  spill: Record<string, number>;
  counts: [number, number, number, number];
  attention: TankStatic[];
  /** Basin-average rain in this step (mm per step). */
  rain: number;
}

/** Per-tank state at the current time step, for the chosen plan mode. */
export function useScenarioView(
  sc: ScenarioPayload | undefined,
  registry: Registry | undefined,
  mode: PlanMode,
  timeIndex: number,
): ScenarioView | null {
  return useMemo(() => {
    if (!sc || !registry) return null;
    const idx = Math.max(0, Math.min(timeIndex, sc.time.length - 1));
    const risk: Record<string, RiskCode> = {};
    const fill: Record<string, number> = {};
    const spill: Record<string, number> = {};
    const counts: [number, number, number, number] = [0, 0, 0, 0];
    for (const [id, t] of Object.entries(sc.tanks)) {
      const r = ((mode === "plan" ? t.risk_plan : t.risk_base)[idx] ?? 0) as RiskCode;
      risk[id] = r;
      fill[id] = (mode === "plan" ? t.fill_plan : t.fill_base)[idx] ?? 0;
      spill[id] = isFlood(t) ? ((mode === "plan" ? t.spill_plan : t.spill_base)[idx] ?? 0) : 0;
      counts[r] += 1;
    }
    const attention = registry.tanks
      .filter((t) => (risk[t.id] ?? 0) >= 2)
      .sort((a, b) => (risk[b.id] ?? 0) - (risk[a.id] ?? 0) || (b.buildings_downstream ?? 0) - (a.buildings_downstream ?? 0) || b.area_ha - a.area_ha);
    return { idx, time: sc.time[idx], risk, fill, spill, counts, attention, rain: sc.basin_rain_mm[idx] ?? 0 };
  }, [sc, registry, mode, timeIndex]);
}

/** Index of the time step with the most tanks at critical level without coordination (flood replays). */
export function peakIndex(s: ScenarioPayload): number {
  const tanks = Object.values(s.tanks).filter(isFlood);
  if (!tanks.length) return 0;
  const n = tanks[0].risk_base.length;
  let best = 0;
  let bestCount = -1;
  for (let i = 0; i < n; i++) {
    const c = tanks.reduce((acc, tk) => acc + (tk.risk_base[i] === 3 ? 1 : 0), 0);
    if (c > bestCount) {
      bestCount = c;
      best = i;
    }
  }
  return best;
}
