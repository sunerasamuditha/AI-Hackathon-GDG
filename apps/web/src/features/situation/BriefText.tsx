import { useQuery } from "@tanstack/react-query";
import { getJson } from "../../lib/api";
import { fmtDateTime, fmtNumber, fmtVolume, hoursLabel } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { ScenarioPayload } from "../../lib/types";

interface Brief {
  text: string;
  model: string | null;
  source: "gemini" | "template";
}

const num = (v: unknown): number => (typeof v === "number" ? v : 0);

/** Gemini-written situation brief (Vertex AI), falling back to a summary built from the model's numbers. */
export function BriefText({ scenario }: { scenario: ScenarioPayload }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const live = scenario.key === "live";
  const brief = useQuery({
    // Live mode is recomputed every few hours on the server, and its brief with it
    queryKey: ["brief", scenario.key, lang, scenario.live?.updated_utc ?? ""],
    queryFn: () => getJson<Brief>(`/api/brief?scenario=${scenario.key}&lang=${lang}`),
    staleTime: live ? 10 * 60_000 : Infinity,
    retry: live ? 2 : 0,
  });
  const m = scenario.metrics;
  const at = (h: number) => fmtDateTime(new Date(new Date(`${scenario.start}:00+05:30`).getTime() + h * 3_600_000).toISOString(), lang);
  let fallback: string;
  if (live) {
    const tanks = Object.values(scenario.tanks);
    const spilling = tanks.filter((x) => (x.risk_base[0] ?? 0) >= 1).length;
    const near = tanks.filter((x) => (x.risk_base[0] ?? 0) >= 2).length;
    const trig = typeof m.trigger_h === "number" ? m.trigger_h : null;
    const heavy = typeof m.heavy_rain_start_h === "number" ? m.heavy_rain_start_h : null;
    fallback =
      trig === null
        ? t("brief.live", {
            spilling: fmtNumber(spilling, lang),
            near: fmtNumber(near, lang),
            rain: fmtNumber(scenario.live?.rain_next_10d_mm ?? null, lang),
            peak: fmtNumber(num(m.basin_peak_24h_mm), lang),
          })
        : t("brief.live.on", {
            heavy: heavy !== null ? at(heavy) : "—",
            peak: fmtNumber(num(m.basin_peak_24h_mm), lang),
            start: at(trig),
          });
  } else if (scenario.regime === "maha_cyclone") {
    fallback = t("brief.flood", {
      rain: fmtNumber(num(m.basin_peak_24h_mm), lang),
      lead: hoursLabel(num(m.warning_lead_h_min), lang),
      critical: fmtNumber(num(m.tanks_reaching_critical_base), lang),
      gates: fmtNumber(num(m.gated_tanks_opened), lang),
      held: fmtVolume(num(m.outflow_volume_base_m3) - num(m.outflow_volume_plan_m3), lang),
    });
  } else {
    fallback = t("brief.drought", {
      days: fmtNumber(num(m.season_days), lang),
      plan: fmtNumber(num(m.harvested_ha_plan), lang),
      base: fmtNumber(num(m.harvested_ha_base), lang),
      naive: fmtNumber(num(m.harvested_ha_naive), lang),
      naivePlanted: fmtNumber(num(m.planted_ha_naive), lang),
      dry: fmtNumber(num(m.tanks_reaching_dead_storage_naive), lang),
    });
  }
  const ai = brief.data?.source === "gemini" ? brief.data : null;
  return (
    <>
      <p className="brief">{ai ? ai.text : fallback}</p>
      <p className="brief-src">{ai ? t("situation.ai") : brief.isLoading ? t("situation.loading") : t("situation.auto")}</p>
    </>
  );
}
