import { useMemo } from "react";
import { X } from "lucide-react";
import { SeriesChart } from "../../components/charts";
import { useTank } from "../../lib/api";
import { durationParts, fmtDate, fmtDateTime, fmtNumber, fmtTime, fmtVolume, tankName } from "../../lib/format";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi, type DrawerTab } from "../../lib/store";
import { isFlood, type EdgeReadings, type Registry, type SatelliteObs, type ScenarioPayload, type TankDetail } from "../../lib/types";
import type { ScenarioView } from "../map/useView";
import { AlertComposer } from "./AlertComposer";
import { CascadeProfile, chainForTank } from "./CascadeProfile";

type Tab = DrawerTab;

export function TankDrawer({ registry, scenario, view, sensors }: { registry: Registry; scenario: ScenarioPayload; view: ScenarioView; sensors?: EdgeReadings }) {
  const t = useT();
  const { selectedTankId, selectTank, lang, scenarioKey, mode, drawerTab: tab, setDrawerTab: setTab } = useUi();
  const tank = registry.tanks.find((x) => x.id === selectedTankId);
  const chain = useMemo(() => (selectedTankId ? chainForTank(registry, selectedTankId) : []), [registry, selectedTankId]);
  const readings = useMemo(() => (sensors?.readings ?? []).filter((r) => r.tank_id === selectedTankId), [sensors, selectedTankId]);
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
    <aside className="float drawer" aria-label={tankName(tank, lang)} data-tour="drawer">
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
                  {series.warning_lead_h !== null && series.warning_lead_h < 0 ? (
                    <div className="kpi alert">
                      <div className="kpi-value">—</div>
                      <div className="kpi-label">{t("tank.warning.before")}</div>
                    </div>
                  ) : (
                    <div className="kpi good">
                      <div className="kpi-value">
                        {durationParts(series.warning_lead_h, lang).value}
                        <span className="kpi-unit">{durationParts(series.warning_lead_h, lang).unit}</span>
                      </div>
                      <div className="kpi-label">{t("tank.warning.lead")}</div>
                    </div>
                  )}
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
            <StartLevel detail={detail.data} />
            {readings.length > 0 && <SensorMini readings={readings} spillCrest={detail.data?.params.max_depth_m ?? null} />}
            <section data-tour="profile">
              <h3 className="section-title">{t("tank.profile.title")}</h3>
              {chain.length > 1 ? (
                <>
                  <CascadeProfile registry={registry} scenario={scenario} chain={chain} idx={view.idx} mode={mode} lang={lang} selectedId={tank.id} onSelect={selectTank} />
                  <p className="xs muted" style={{ margin: "4px 0 0" }}>
                    {t("tank.profile.hint")}
                  </p>
                </>
              ) : (
                <p className="small muted" style={{ margin: 0 }}>
                  {t("tank.profile.empty")}
                </p>
              )}
            </section>
            <div data-tour="alert">
              <AlertComposer key={`${tank.id}-${scenarioKey}`} tankId={tank.id} />
            </div>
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
  const plan = detail.cascade_plan;
  const a = plan.action;
  // Quiet Live days: no heavy rain ahead, nothing to do but keep watching (never the cyclone warning)
  const monitor = a?.advisory_mode === "monitor";
  let text: string;
  let tone = "";
  if (flood) {
    if (monitor) text = t("tank.plan.monitor");
    else if (a && a.recommended_notch > 0) text = t("tank.plan.gate", { n: a.recommended_notch, max: a.max_notches });
    else {
      text = t("tank.plan.warn");
      tone = "warn";
    }
  } else {
    // The final allocation (after water budgets and the half-hectare rule), the same number as the Plan page
    const frac = a?.yala_bethma_fraction ?? 1;
    text = frac <= 0 ? t("tank.plan.bethma.none") : t("tank.plan.bethma", { pct: fmtNumber(100 * frac, lang) });
    if (frac <= 0) tone = "warn";
  }
  const status = monitor ? "MONITOR" : (plan.solver_status ?? "NOT_NEEDED");
  const statusKey = !flood && status === "NOT_NEEDED" ? "plan.status.NOT_NEEDED.drought" : `plan.status.${status}`;
  const noteKey = status === "INFEASIBLE" ? "plan.note.infeasible" : status === "UNKNOWN" || status === "MODEL_INVALID" ? "plan.note.unknown" : null;
  return (
    <>
      <div className={`callout ${tone}`}>{text}</div>
      {noteKey && <p className="small muted">{t(noteKey as MessageKey)}</p>}
      {!monitor &&
        plan.crew.map((c) => (
          <div key={c.crew_id} className="callout">
            {t("tank.plan.crew", { crew: c.crew_id, task: c.task_type.replace(/_/g, " "), eta: c.eta_minutes })}
          </div>
        ))}
      <p className="xs muted">{t(statusKey as MessageKey)}</p>
    </>
  );
}

function StartLevel({ detail }: { detail?: TankDetail }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const live = useUi((s) => s.scenarioKey === "live");
  const sc = detail?.scenario;
  if (!sc) return null;
  const when = sc.initial_observed_utc ? fmtDate(sc.initial_observed_utc.replace("Z", ":00Z"), lang) : "";
  const text =
    sc.initial_source === "satellite"
      ? t(live ? "tank.start.live" : "tank.start.satellite", { date: when })
      : sc.initial_source === "satellite_median"
        ? t("tank.start.median", { date: when })
        : t("tank.start.assumed");
  return (
    <p className="small" style={{ margin: 0 }} data-tour="start-level">
      <span className={`chip ${sc.initial_source === "assumed" ? "estimated" : "satellite"}`} style={{ marginRight: 6 }}>
        {t("tank.start")}
      </span>
      {text}
    </p>
  );
}

function SensorMini({ readings, spillCrest }: { readings: EdgeReadings["readings"]; spillCrest: number | null }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const latest = readings[0];
  const level = latest.kalman_level_m ?? latest.water_level_m;
  const trend = latest.kalman_trend_m_per_hr ?? 0;
  const trendText =
    Math.abs(trend) < 0.005
      ? t("sensor.steady")
      : trend > 0
        ? t("sensor.rising", { v: fmtNumber(trend * 100, lang, 1) })
        : t("sensor.falling", { v: fmtNumber(-trend * 100, lang, 1) });
  return (
    <section className="callout" aria-live="polite">
      <div className="sensor-head">
        <span className="live-pill">
          <i /> {t("sensor.live")}
        </span>
        <strong>
          {fmtNumber(level, lang, 2)} m
        </strong>
        <span className="small muted">{trendText}</span>
      </div>
      <div className="xs muted" style={{ marginTop: 4 }}>
        {t("sensor.device", { id: latest.device_id })} · {latest.received_utc ? fmtTime(latest.received_utc, lang) : ""}
        {spillCrest !== null && level < spillCrest && <> · {t("sensor.spill", { m: fmtNumber(spillCrest - level, lang, 2) })}</>}
      </div>
    </section>
  );
}

const STORM = ["2025-11-24", "2025-12-04"];

function HistoryTab({ detail }: { detail?: TankDetail }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  if (!detail) return <p className="muted small">{t("common.loading")}</p>;
  const s2 = detail.satellite.s2_monthly.filter((o) => (o.valid_frac ?? 0) >= 0.7);
  const s1: SatelliteObs[] = [...detail.satellite.s1_ditwah, ...detail.satellite.s1_yala, ...(detail.satellite.s1_recent ?? [])]
    .filter((o, i, all) => all.findIndex((x) => x.time === o.time) === i)
    .sort((a, b) => (a.time ?? "").localeCompare(b.time ?? ""));
  if (s2.length === 0 && s1.length === 0) return <div className="callout">{t("tank.satellite.none")}</div>;
  const full = Math.max(0.01, ...s1.map((o) => o.water_ha));
  return (
    <>
      {s1.length > 0 && (
        <section>
          <h3 className="section-title">{t("tank.radar")}</h3>
          <div className="radar-dots" role="img" aria-label={t("tank.radar")}>
            {s1.map((o) => {
              const day = (o.time ?? "").slice(0, 10);
              const pct = Math.round((100 * o.water_ha) / full);
              return (
                <span
                  key={o.time}
                  className={day >= STORM[0] && day <= STORM[1] ? "event" : undefined}
                  style={{ height: `${Math.max(4, pct)}%` }}
                  title={`${fmtDate(day, lang)} · ${o.satellite ?? "Sentinel-1"} · ${pct}%`}
                />
              );
            })}
          </div>
          <div className="radar-axis">
            <span>{fmtDate((s1[0].time ?? "").slice(0, 10), lang)}</span>
            <span>{fmtDate((s1[s1.length - 1].time ?? "").slice(0, 10), lang)}</span>
          </div>
          <p className="xs muted" style={{ margin: "4px 0 0" }}>
            {t("tank.radar.hint")}
          </p>
        </section>
      )}
      {s2.length > 0 && (
        <section>
          <h3 className="section-title">{t("tank.optical")}</h3>
          <SeriesChart
            plan={s2.map((o) => (100 * o.water_ha) / Math.max(detail.area_ha, 0.1))}
            ariaLabel={t("tank.optical")}
            planLabel="Sentinel-2"
            yMax={120}
          />
          <p className="xs muted" style={{ margin: "4px 0 0" }}>
            {t("tank.optical.hint")}
          </p>
        </section>
      )}
    </>
  );
}

const PROV_KINDS = ["measured", "derived", "estimated", "provisional", "satellite", "assumed"];

/** "measured:OpenStreetMap polygon" -> ["measured", "OpenStreetMap polygon"]; a line without a known kind (the
 * names note) keeps its whole text as the description under a neutral "Note" chip. */
function provParts(v: string): [string, string] {
  const i = v.indexOf(":");
  const kind = i > 0 ? v.slice(0, i) : "";
  return PROV_KINDS.includes(kind) ? [kind, v.slice(i + 1)] : ["note", v];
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
          {Object.entries(detail.provenance).map(([field, src]) => {
            const [kind, what] = provParts(src);
            return (
              <li key={field} className="small" style={{ display: "flex", gap: 8, alignItems: "baseline" }}>
                <span className={`chip ${kind}`}>{t(`prov.${kind}` as MessageKey)}</span>
                <span>
                  <strong>{field.replace(/_/g, " ")}</strong> <span className="muted">{what}</span>
                </span>
              </li>
            );
          })}
        </ul>
      </section>
      <p className="xs muted">
        {t("tank.osm")}: {detail.osm_ids.join(", ")}
      </p>
    </>
  );
}
