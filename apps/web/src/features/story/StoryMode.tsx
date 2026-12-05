import { useEffect, useMemo } from "react";
import { X } from "lucide-react";
import { useScenario } from "../../lib/api";
import { fmtNumber } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import { isFlood, type FloodTank, type Registry, type ScenarioPayload } from "../../lib/types";

const num = (v: unknown): number => (typeof v === "number" ? v : 0);

/** Index of the time step with the most tanks at critical level (without coordination). */
function peakIndex(s: ScenarioPayload): number {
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

export default function StoryMode({ registry, scenario: _current }: { registry: Registry; scenario: ScenarioPayload }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const step = useUi((s) => s.storyStep) ?? 0;
  const { setStoryStep, setScenario, setMode, setTimeIndex, selectTank, setCopilotOpen } = useUi();
  const flood = useScenario("ditwah_2025");
  const drought = useScenario("yala_2026");

  const f = flood.data;
  const d = drought.data;
  const topTank = useMemo(() => {
    if (!f) return null;
    const rows = Object.entries(f.tanks) as [string, FloodTank][];
    return rows.sort((a, b) => a[1].min_freeboard_plan_m - b[1].min_freeboard_plan_m)[0]?.[0] ?? null;
  }, [f]);

  const steps = useMemo(
    () => [
      { title: t("story.1.title", { n: registry.counts.tanks }), body: t("story.1.body") },
      { title: t("story.2.title"), body: t("story.2.body", { rain: fmtNumber(num(f?.metrics.basin_peak_24h_mm), lang) }) },
      { title: t("story.3.title"), body: t("story.3.body") },
      { title: t("story.4.title"), body: t("story.4.body", { critical: fmtNumber(num(f?.metrics.tanks_reaching_critical_base), lang) }) },
      { title: t("story.5.title"), body: t("story.5.body") },
      { title: t("story.6.title"), body: t("story.6.body") },
      {
        title: t("story.7.title"),
        body: t("story.7.body", { plan: fmtNumber(num(d?.metrics.planted_ha_plan), lang), base: fmtNumber(num(d?.metrics.planted_ha_base), lang) }),
      },
      { title: t("story.8.title"), body: t("story.8.body") },
    ],
    [t, registry, f, d, lang],
  );

  useEffect(() => {
    if (!f) return;
    const stepH = f.step_hours;
    const trigger = Math.round(num(f.metrics.trigger_h) / stepH);
    const peak = peakIndex(f);
    const actions: (() => void)[] = [
      () => {
        setScenario("ditwah_2025");
        selectTank(null);
        setCopilotOpen(false);
      },
      () => {
        setScenario("ditwah_2025");
        setMode("plan");
        setTimeIndex(0);
        selectTank(null);
      },
      () => {
        setMode("plan");
        setTimeIndex(trigger);
      },
      () => {
        setMode("base");
        setTimeIndex(peak);
        selectTank(null);
      },
      () => {
        setScenario("ditwah_2025");
        setMode("plan");
        setTimeIndex(peak);
        selectTank(null);
      },
      () => {
        setScenario("ditwah_2025");
        setMode("plan");
        setTimeIndex(Math.max(trigger, 0));
        selectTank(topTank);
        setCopilotOpen(false);
      },
      () => {
        selectTank(null);
        setScenario("yala_2026");
        setMode("plan");
        setTimeIndex(Math.round(((d?.time.length ?? 2) - 1) * 0.8));
      },
      () => {
        selectTank(null);
        setCopilotOpen(true);
      },
    ];
    actions[Math.min(step, actions.length - 1)]();
    // Apply each step once when it is entered; data loading must not re-run it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, Boolean(f)]);

  const s = steps[Math.min(step, steps.length - 1)];
  const last = step >= steps.length - 1;
  return (
    <section className="float story" aria-live="polite" aria-label={t("nav.story")}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 10, alignItems: "start" }}>
        <h3>{s.title}</h3>
        <button type="button" className="btn btn-icon btn-ghost btn-sm" aria-label={t("common.close")} onClick={() => setStoryStep(null)}>
          <X size={16} />
        </button>
      </div>
      <p>{s.body}</p>
      <div className="story-foot">
        <span className="xs muted">{t("story.of", { i: step + 1, n: steps.length })}</span>
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" className="btn btn-sm" disabled={step === 0} onClick={() => setStoryStep(Math.max(0, step - 1))}>
            {t("story.back")}
          </button>
          <button type="button" className="btn btn-sm btn-primary" onClick={() => setStoryStep(last ? null : step + 1)}>
            {last ? t("story.end") : t("story.next")}
          </button>
        </div>
      </div>
    </section>
  );
}
