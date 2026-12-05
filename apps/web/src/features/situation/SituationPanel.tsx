import { useMemo, useState } from "react";
import { Sparkles } from "lucide-react";
import { useConfig, useScenarios } from "../../lib/api";
import { fmtNumber, fmtVolume, hoursLabel, tankName } from "../../lib/format";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { Registry, RiskCode, ScenarioPayload } from "../../lib/types";
import type { ScenarioView } from "../map/useView";
import { BriefText } from "./BriefText";
import { ForecastCard } from "./ForecastCard";

interface Props {
  registry: Registry;
  scenario: ScenarioPayload;
  view: ScenarioView;
}

const num = (v: unknown): number | null => (typeof v === "number" ? v : null);

export function SituationPanel({ registry, scenario, view }: Props) {
  const t = useT();
  const { lang, mode, setMode, scenarioKey, setScenario, selectedTankId, selectTank } = useUi();
  const scenarios = useScenarios();
  const config = useConfig();
  const m = scenario.metrics;
  const flood = scenario.regime === "maha_cyclone";
  const riskKey = (c: RiskCode) => `risk.${flood ? "flood" : "drought"}.${c}` as MessageKey;

  const kpis = useMemo(() => {
    if (flood) {
      const held = scenario.timing.find((o) => o.lead_h === 48)?.outflow_avoided_m3 ?? null;
      return [
        { label: t("kpi.critical"), value: fmtNumber(view.counts[3], lang), tone: view.counts[3] > 0 ? "alert" : "" },
        { label: t("kpi.warning"), value: fmtNumber(view.counts[2], lang), tone: "" },
        { label: t("kpi.leadtime"), value: hoursLabel(num(m.warning_lead_h_median), lang), sub: t("kpi.leadtime.sub"), tone: "good" },
        { label: t("kpi.heldback"), value: fmtVolume(held, lang), sub: t("kpi.heldback.sub"), tone: "" },
      ];
    }
    const ha = (v: unknown) => `${fmtNumber(num(v), lang)} ${t("common.ha")}`;
    return [
      {
        label: t("kpi.grown"),
        value: ha(mode === "plan" ? m.planted_ha_plan : m.planted_ha_base),
        sub: t("kpi.grown.sub", { base: fmtNumber(num(m.planted_ha_base), lang) }),
        tone: mode === "plan" ? "good" : "",
      },
      { label: t("kpi.ofc"), value: ha(mode === "plan" ? m.ofc_ha_plan : 0), sub: t("kpi.ofc.sub"), tone: "" },
      {
        label: t("kpi.dry"),
        value: fmtNumber(num(mode === "plan" ? m.tanks_reaching_dead_storage_plan : m.tanks_reaching_dead_storage_base), lang),
        tone: "",
      },
      {
        label: t("kpi.noplan"),
        value: t("kpi.noplan.value", { harvest: fmtNumber(num(m.harvested_ha_naive), lang), planted: fmtNumber(num(m.planted_ha_naive), lang) }),
        sub: t("kpi.noplan.sub", { dry: fmtNumber(num(m.tanks_reaching_dead_storage_naive), lang) }),
        tone: "alert",
      },
    ];
  }, [flood, scenario, view, m, lang, mode, t]);

  return (
    <aside className="float panel-left" aria-label={t("situation.title")}>
      <div className="panel-scroll">
        <div style={{ display: "grid", gap: 10 }}>
          <label className="sr-only" htmlFor="scenario-select">
            {t("scenario.label")}
          </label>
          <select id="scenario-select" className="select" value={scenarioKey} onChange={(e) => setScenario(e.target.value)}>
            {(scenarios.data ?? []).map((s) => (
              <option key={s.key} value={s.key}>
                {t(`scenario.${s.key}` as MessageKey)}
              </option>
            ))}
          </select>
          <div className="segmented" role="group" aria-label={t("mode.hint")} style={{ width: "100%" }}>
            <button type="button" aria-pressed={mode === "plan"} onClick={() => setMode("plan")} style={{ flex: 1 }}>
              {t("mode.plan")}
            </button>
            <button type="button" aria-pressed={mode === "base"} onClick={() => setMode("base")} style={{ flex: 1 }}>
              {t("mode.base")}
            </button>
          </div>
        </div>

        <section>
          <h2 className="section-title">{t("situation.title")}</h2>
          <BriefText scenario={scenario} />
          <p className="brief-src">
            <Sparkles size={13} aria-hidden="true" />
            {t("situation.area", { tanks: registry.counts.tanks, cascades: registry.counts.multi_tank_cascades, area: fmtNumber(registry.study_area.area_km2, lang) })}
          </p>
        </section>

        <div className="kpi-grid">
          {kpis.map((k) => (
            <div key={k.label} className={`kpi ${k.tone}`}>
              <div className="kpi-value">{k.value}</div>
              <div className="kpi-label">{k.label}</div>
              {"sub" in k && k.sub && <div className="kpi-sub">{k.sub}</div>}
            </div>
          ))}
        </div>

        {config.data?.features.forecast && <ForecastCard />}

        <section>
          <h2 className="section-title">{t("situation.attention")}</h2>
          {view.attention.length === 0 ? (
            <p className="small muted" style={{ margin: 0 }}>
              {t("situation.attention.none")}
            </p>
          ) : (
            <ul className="tank-list">
              {view.attention.slice(0, 8).map((tank) => (
                <li key={tank.id}>
                  <button type="button" className="tank-row" aria-current={tank.id === selectedTankId} onClick={() => selectTank(tank.id)}>
                    <span className="dot" style={{ background: `var(--risk-${view.risk[tank.id]})` }} />
                    <span style={{ minWidth: 0 }}>
                      <span className="tank-row-name" style={{ display: "block" }}>
                        {tankName(tank, lang)}
                      </span>
                      <span className="tank-row-meta">{t(riskKey(view.risk[tank.id]))}</span>
                    </span>
                    <span className="tank-row-val">{fmtNumber(view.fill[tank.id], lang)}%</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <TankBrowser registry={registry} view={view} />
      </div>
    </aside>
  );
}

function TankBrowser({ registry, view }: { registry: Registry; view: ScenarioView }) {
  const t = useT();
  const { lang, selectedTankId, selectTank } = useUi();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<"all" | "attention" | "major">("all");
  const list = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return registry.tanks
      .filter((tank) => {
        if (filter === "attention" && (view.risk[tank.id] ?? 0) < 2) return false;
        if (filter === "major" && tank.size_class === "minor") return false;
        if (!needle) return true;
        return [tank.name_en, tank.name_si, tank.name_ta, tank.nearest_place].some((s) => s?.toLowerCase().includes(needle));
      })
      .slice(0, 300);
  }, [registry, view, q, filter]);
  return (
    <section>
      <h2 className="section-title">{t("list.count", { n: registry.tanks.length })}</h2>
      <div style={{ display: "grid", gap: 8, marginBottom: 6 }}>
        <label className="sr-only" htmlFor="tank-search">
          {t("list.search")}
        </label>
        <input id="tank-search" className="input" type="search" placeholder={t("list.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="segmented" role="group" aria-label={t("list.search")}>
          {(["all", "attention", "major"] as const).map((f) => (
            <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}>
              {t(`list.filter.${f}` as MessageKey)}
            </button>
          ))}
        </div>
      </div>
      <ul className="tank-list">
        {list.map((tank) => (
          <li key={tank.id}>
            <button type="button" className="tank-row" aria-current={tank.id === selectedTankId} onClick={() => selectTank(tank.id)}>
              <span className="dot" style={{ background: `var(--risk-${view.risk[tank.id] ?? 0})` }} />
              <span className="tank-row-name">{tankName(tank, lang)}</span>
              <span className="tank-row-val muted">
                {fmtNumber(tank.area_ha, lang, tank.area_ha < 10 ? 1 : 0)} {t("common.ha")}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
