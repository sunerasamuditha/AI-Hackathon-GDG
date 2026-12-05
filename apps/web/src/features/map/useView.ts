import { useMemo } from "react";
import type { PlanMode, Registry, RiskCode, ScenarioPayload, TankStatic } from "../../lib/types";

export interface ScenarioView {
  idx: number;
  time: string;
  risk: Record<string, RiskCode>;
  fill: Record<string, number>;
  counts: [number, number, number, number];
  attention: TankStatic[];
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
    const counts: [number, number, number, number] = [0, 0, 0, 0];
    for (const [id, t] of Object.entries(sc.tanks)) {
      const r = ((mode === "plan" ? t.risk_plan : t.risk_base)[idx] ?? 0) as RiskCode;
      risk[id] = r;
      fill[id] = (mode === "plan" ? t.fill_plan : t.fill_base)[idx] ?? 0;
      counts[r] += 1;
    }
    const attention = registry.tanks
      .filter((t) => (risk[t.id] ?? 0) >= 2)
      .sort((a, b) => (risk[b.id] ?? 0) - (risk[a.id] ?? 0) || (b.buildings_downstream ?? 0) - (a.buildings_downstream ?? 0) || b.area_ha - a.area_ha);
    return { idx, time: sc.time[idx], risk, fill, counts, attention };
  }, [sc, registry, mode, timeIndex]);
}
