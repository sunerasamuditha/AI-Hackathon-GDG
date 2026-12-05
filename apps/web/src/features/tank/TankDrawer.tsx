import { useState } from "react";
import { X } from "lucide-react";
import { SeriesChart } from "../../components/charts";
import { useTank } from "../../lib/api";
import { fmtDateTime, fmtNumber, fmtVolume, hoursLabel, tankName } from "../../lib/format";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import { isFlood, type Registry, type ScenarioPayload, type TankDetail } from "../../lib/types";
import type { ScenarioView } from "../map/useView";
import { AlertComposer } from "./AlertComposer";

type Tab = "now" | "plan" | "history" | "details";

export function TankDrawer({ registry, scenario, view }: { registry: Registry; scenario: ScenarioPayload; view: ScenarioView }) {
  const t = useT();
  const { selectedTankId, selectTank, lang, scenarioKey, mode } = useUi();
  const [tab, setTab] = useState<Tab>("now");
  const tank = registry.tanks.find((x) => x.id === selectedTankId);
  const detail = useTank(selectedTankId, scenarioKey);
  if (!tank) return null;
  const series = scenario.tanks[tank.id];
  const flood = scenario.regime === "maha_cyclone";
  const code = view.risk[tank.id] ?? 0;
  const riskLabel = t(`risk.${flood ? "flood" : "drought"}.${code}` as MessageKey);
  const names = [tank.name_si, tank.name_ta].filter(Boolean).join(" · ");
  const tabs: { id: Tab; label: string }[] = [
    { id: "now", label: t("tank.tab.now") },
    { id: "plan", label: t("tank.tab.plan") },
    { id: "history", label: t("tank.tab.history") },
    { id: "details", label: t("tank.tab.details") },
  ];

  return (
    <aside className="float drawer" aria-label={tankName(tank, lang)}>
      <div className="drawer-head">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 10, alignItems: "flex-start" }}>
          <div style={{ minWidth: 0 }}>
            <h2 className="drawer-title">{tankName(tank, lang)}</h2>
            {names && lang === "en" && <div className="drawer-names">{names}</div>}
            {lang !== "en" && <div className="drawer-names">{tank.name_en}</div>}
          </div>
          <button type="button" className="btn btn-icon btn-ghost" aria-label={t("tank.close")} onClick={() => selectTank(null)}>
            <X size={18} />
          </button>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <span className={`pill r${code}`}>{riskLabel}</span>
          <span className="chip">{t(`tank.class.${tank.size_class}` as MessageKey)}</span>
          <span className="chip">
            {fmtNumber(tank.area_ha, lang, tank.area_ha < 10 ? 1 : 0)} {t("common.ha")}
          </span>
        </div>
      </div>
      <div className="tabs" role="tablist">
        {tabs.map((x) => (
          <button key={x.id} type="button" role="tab" aria-selected={tab === x.id} onClick={() => setTab(x.id)}>
            {x.label}
          </button>
        ))}
      </div>
      <div className="drawer-body" role="tabpanel">
        {tab === "now" && series && (
          <>
            <div className="kpi-grid">
              <div className="kpi">
                <div className="kpi-value">{fmtNumber(view.fill[tank.id], lang)}%</div>
                <div className="kpi-label">{t("tank.fill")}</div>
              </div>
              {isFlood(series) ? (
                <>
                  <div className={`kpi ${(mode === "plan" ? series.min_freeboard_plan_m : series.min_freeboard_base_m) < 0.25 ? "alert" : ""}`}>
                    <div className="kpi-value">
                      {fmtNumber(mode === "plan" ? series.min_freeboard_plan_m : series.min_freeboard_base_m, lang, 2)} {t("common.m")}
                    </div>
                    <div className="kpi-label">{t("tank.freeboard")}</div>
                  </div>
                  <div className="kpi">
                    <div className="kpi-value">
                      {(() => {
                        const crit = mode === "plan" ? series.first_critical_h_plan : series.first_critical_h_base;
                        return crit === null ? "—" : fmtDateTime(addHours(scenario.start, crit), lang);
                      })()}
                    </div>
                    <div className="kpi-label">{(mode === "plan" ? series.first_critical_h_plan : series.first_critical_h_base) === null ? t("tank.critical.never") : t("tank.critical.when")}</div>
                  </div>
                  <div className="kpi good">
                    <div className="kpi-value">{hoursLabel(series.warning_lead_h, lang)}</div>
                    <div className="kpi-label">{t("tank.warning.lead")}</div>
                  </div>
                </>
              ) : (
                <>
                  <div className="kpi">
                    <div className="kpi-value">
                      {(mode === "plan" ? series.plan.dead_storage_day : series.base.dead_storage_day) === null
                        ? "✓"
                        : t("tank.dry.day", { day: fmtNumber(mode === "plan" ? series.plan.dead_storage_day : series.base.dead_storage_day, lang) })}
                    </div>
                    <div className="kpi-label">{(mode === "plan" ? series.plan.dead_storage_day : series.base.dead_storage_day) === null ? t("tank.dry.never") : t("kpi.dry")}</div>
                  </div>
                  <div className="kpi good">
                    <div className="kpi-value">
                      {fmtNumber(mode === "plan" ? series.plan.harvested_ha : series.base.harvested_ha, lang, 1)} {t("common.ha")}
                    </div>
                    <div className="kpi-label">{t("tank.harvest")}</div>
                  </div>
                </>
              )}
              <div className="kpi">
                <div className="kpi-value">{tank.buildings_downstream === null ? "—" : fmtNumber(tank.buildings_downstream, lang)}</div>
                <div className="kpi-label">{t("tank.buildings")}</div>
                {tank.buildings_downstream === null && <div className="kpi-sub">{t("tank.buildings.unknown")}</div>}
              </div>
            </div>
            <section>
              <h3 className="section-title">{t("tank.chart.title")}</h3>
              <SeriesChart
                plan={series.fill_plan}
                base={series.fill_base}
                nowIndex={view.idx}
                yMax={flood ? 120 : 100}
                ariaLabel={t("tank.chart.title")}
                planLabel={t("tank.chart.plan")}
                baseLabel={t("tank.chart.base")}
              />
            </section>
            <AlertComposer tankId={tank.id} />
          </>
        )}
        {tab === "plan" && <PlanTab detail={detail.data} flood={flood} />}
        {tab === "history" && <HistoryTab detail={detail.data} />}
        {tab === "details" && <DetailsTab detail={detail.data} registry={registry} />}
      </div>
    </aside>
  );
}

function addHours(startIso: string, h: number): string {
  const d = new Date(`${startIso}:00+05:30`);
  d.setHours(d.getHours() + h);
  return d.toISOString();
}

function PlanTab({ detail, flood }: { detail?: TankDetail; flood: boolean }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  if (!detail?.cascade_plan) return <p className="muted small">{t("common.loading")}</p>;
  const a = detail.cascade_plan.action;
  let text = t("tank.plan.warn");
  if (a && flood && a.recommended_notch > 0) text = t("tank.plan.gate", { n: a.recommended_notch, max: a.max_notches });
  if (a && !flood) text = t("tank.plan.bethma", { pct: fmtNumber(100 * (a.yala_bethma_fraction ?? 1), lang) });
  return (
    <>
      <div className={`callout ${flood && (!a || a.recommended_notch === 0) ? "warn" : ""}`}>{text}</div>
      {detail.cascade_plan.note && <p className="small muted">{detail.cascade_plan.note}</p>}
      {detail.cascade_plan.crew.map((c) => (
        <div key={c.crew_id} className="callout">
          {t("tank.plan.crew", { crew: c.crew_id, task: c.task_type.replace(/_/g, " "), eta: c.eta_minutes })}
        </div>
      ))}
      <p className="xs muted">{t(`plan.status.${detail.cascade_plan.solver_status ?? "NOT_NEEDED"}` as MessageKey)}</p>
    </>
  );
}

function HistoryTab({ detail }: { detail?: TankDetail }) {
  const t = useT();
  if (!detail) return <p className="muted small">{t("common.loading")}</p>;
  const s2 = detail.satellite.s2_monthly.filter((o) => (o.valid_frac ?? 0) >= 0.7);
  if (s2.length === 0) return <div className="callout">{t("tank.satellite.none")}</div>;
  return (
    <section>
      <h3 className="section-title">{t("tank.satellite")}</h3>
      <SeriesChart
        plan={s2.map((o) => (100 * o.water_ha) / Math.max(detail.area_ha, 0.1))}
        ariaLabel={t("tank.satellite")}
        planLabel="Sentinel-2"
        yMax={120}
      />
    </section>
  );
}

function provClass(v: string): string {
  return v.split(":")[0] ?? "estimated";
}

function DetailsTab({ detail, registry }: { detail?: TankDetail; registry: Registry }) {
  const t = useT();
  const { lang, selectTank } = useUi();
  if (!detail) return <p className="muted small">{t("common.loading")}</p>;
  const byId = new Map(registry.tanks.map((x) => [x.id, x] as const));
  const down = detail.downstream_id ? byId.get(detail.downstream_id) : undefined;
  const p = detail.params;
  const cascade = registry.cascades.find((c) => c.id === detail.cascade_id);
  return (
    <>
      <dl className="facts">
        <dt>{t("tank.area")}</dt>
        <dd>
          {fmtNumber(detail.area_ha, lang, 1)} {t("common.ha")}
        </dd>
        <dt>{t("tank.capacity")}</dt>
        <dd>{fmtVolume(p.capacity_m3, lang)}</dd>
        <dt>{t("tank.depth")}</dt>
        <dd>
          {fmtNumber(p.max_depth_m, lang, 1)} {t("common.m")}
        </dd>
        <dt>{t("tank.catchment")}</dt>
        <dd>
          {fmtNumber(detail.catchment_km2, lang, 1)} {t("common.km2")}
        </dd>
        <dt>{t("tank.elevation")}</dt>
        <dd>
          {fmtNumber(detail.elevation_m, lang, 0)} {t("common.m")}
        </dd>
        <dt>{t("tank.sluice")}</dt>
        <dd>
          {p.sluice_diameter_mm} mm · {fmtNumber(p.sluice_q_max_m3s, lang, 2)} m³/s
        </dd>
        <dt>{t("tank.command")}</dt>
        <dd>
          {fmtNumber(p.command_ha, lang)} {t("common.ha")}
        </dd>
        <dt>{t("tank.cascade")}</dt>
        <dd>{cascade?.name_en ?? "—"}</dd>
        <dt>{t("tank.flowsto")}</dt>
        <dd>
          {down ? (
            <button type="button" className="btn btn-sm" onClick={() => selectTank(down.id)}>
              {tankName(down, lang)}
            </button>
          ) : (
            t("tank.flowsto.none")
          )}
        </dd>
        <dt>{t("tank.fedby")}</dt>
        <dd>{detail.upstream_ids.length === 0 ? t("tank.fedby.none") : fmtNumber(detail.upstream_ids.length, lang)}</dd>
        {detail.jrc_occurrence_pct !== null && (
          <>
            <dt>{t("tank.water40")}</dt>
            <dd>{fmtNumber(detail.jrc_occurrence_pct, lang)}%</dd>
          </>
        )}
      </dl>
      {detail.land_cover_1km && (
        <section>
          <h3 className="section-title">{t("tank.landcover")}</h3>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {Object.entries(detail.land_cover_1km)
              .sort((a, b) => b[1] - a[1])
              .slice(0, 5)
              .map(([k, v]) => (
                <span key={k} className="chip">
                  {k.replace(/_/g, " ")} {fmtNumber(v, lang)}%
                </span>
              ))}
          </div>
        </section>
      )}
      <section>
        <h3 className="section-title">{t("tank.provenance")}</h3>
        <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 6 }}>
          {Object.entries(detail.provenance).map(([field, src]) => (
            <li key={field} className="small" style={{ display: "flex", gap: 8, alignItems: "baseline" }}>
              <span className={`chip ${provClass(src)}`}>{t(`prov.${provClass(src)}` as MessageKey)}</span>
              <span>
                <strong>{field.replace(/_/g, " ")}</strong> <span className="muted">{src.split(":").slice(1).join(":")}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>
      <p className="xs muted">
        {t("tank.osm")}: {detail.osm_ids.join(", ")}
      </p>
    </>
  );
}
