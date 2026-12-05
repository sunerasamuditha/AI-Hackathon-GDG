import { useQuery } from "@tanstack/react-query";
import { getJson } from "../../lib/api";
import { fmtNumber, fmtVolume, hoursLabel } from "../../lib/format";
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
  const brief = useQuery({
    queryKey: ["brief", scenario.key, lang],
    queryFn: () => getJson<Brief>(`/api/brief?scenario=${scenario.key}&lang=${lang}`),
    staleTime: Infinity,
    retry: 0,
  });
  const m = scenario.metrics;
  const fallback =
    scenario.regime === "maha_cyclone"
      ? t("brief.flood", {
          rain: fmtNumber(num(m.basin_peak_24h_mm), lang),
          lead: hoursLabel(num(m.warning_lead_h_min), lang),
          critical: fmtNumber(num(m.tanks_reaching_critical_base), lang),
          gates: fmtNumber(num(m.gated_tanks_opened), lang),
          held: fmtVolume(scenario.timing.find((o) => o.lead_h === 48)?.outflow_avoided_m3 ?? 0, lang),
        })
      : t("brief.drought", {
          days: fmtNumber(num(m.season_days), lang),
          plan: fmtNumber(num(m.planted_ha_plan), lang),
          base: fmtNumber(num(m.planted_ha_base), lang),
          naive: fmtNumber(num(m.harvested_ha_naive), lang),
          naivePlanted: fmtNumber(num(m.planted_ha_naive), lang),
          dry: fmtNumber(num(m.tanks_reaching_dead_storage_naive), lang),
        });
  const ai = brief.data?.source === "gemini" ? brief.data : null;
  return (
    <>
      <p className="brief">{ai ? ai.text : fallback}</p>
      <p className="brief-src">{ai ? t("situation.ai") : brief.isLoading ? t("situation.loading") : t("situation.auto")}</p>
    </>
  );
}
