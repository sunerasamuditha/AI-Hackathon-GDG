import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Sparkles } from "lucide-react";
import { getJson, LIVE_STALE_MS, postJson, useApprovals, useCascadeFacts, useRegistry, useScenario, useScenarios, type Approval, type Explanation } from "../../lib/api";
import { LoadError } from "../../components/LoadError";
import { fmtDateTime, fmtNumber, fmtVolume, hoursLabel, tankName } from "../../lib/format";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import { isFlood, type Cascade, type DroughtTank, type FloodTank, type Registry, type ScenarioPayload } from "../../lib/types";
import { RainBars } from "../../components/charts";
import { peakIndex } from "../map/useView";
import { CascadeProfile, chainForCascade } from "../tank/CascadeProfile";

const num = (v: unknown): number | null => (typeof v === "number" ? v : null);

function hourIso(scenario: ScenarioPayload, h: number): string {
  const start = new Date(`${scenario.start}:00+05:30`);
  return new Date(start.getTime() + h * 3_600_000).toISOString();
}

export default function PlanPage() {
  const t = useT();
  const { lang, scenarioKey, setScenario, planCascade: picked, setPlanCascade: setPicked } = useUi();
  const scenarios = useScenarios();
  const registry = useRegistry();
  const scenario = useScenario(scenarioKey);

  const cascades = useMemo(() => [...(registry.data?.cascades ?? [])].sort((a, b) => b.tank_count - a.tank_count || b.water_area_ha - a.water_area_ha), [registry.data]);
  const cascadeId = picked && cascades.some((c) => c.id === picked) ? picked : (cascades[0]?.id ?? null);

  if (registry.error || scenario.error) {
    const retry = () => [registry, scenario].forEach((q) => q.error && void q.refetch());
    return <LoadError message={(registry.error ?? scenario.error)!.message} onRetry={retry} />;
  }
  if (!registry.data || !scenario.data) {
    return (
      <main className="page">
        <div className="page-inner muted">{t("common.loading")}</div>
      </main>
    );
  }
  const sc = scenario.data;
  const flood = sc.regime === "maha_cyclone";
  const cascade = cascades.find((c) => c.id === cascadeId) ?? null;

  return (
    <main className="page">
      <div className="page-inner">
        <header className="page-head">
          <div>
            <h1 className="page-title">{t("plan.title")}</h1>
            <p className="page-lede">{t("plan.subtitle")}</p>
          </div>
          <div>
            <label className="sr-only" htmlFor="plan-scenario">
              {t("scenario.label")}
            </label>
            <select id="plan-scenario" className="select" value={scenarioKey} onChange={(e) => setScenario(e.target.value)}>
              {[...(scenarios.data ?? [])]
                .sort((a, b) => Number(b.key === "live") - Number(a.key === "live"))
                .map((s) => (
                  <option key={s.key} value={s.key}>
                    {t(`scenario.${s.key}` as MessageKey)}
                  </option>
                ))}
            </select>
          </div>
        </header>

        {sc.key !== "live" && (
          <p className="scenario-hint" style={{ margin: "-10px 0 0" }}>
            {t(`scenario.${sc.key}.hint` as MessageKey)}
          </p>
        )}
        {sc.key === "live" ? <LiveOverview scenario={sc} /> : flood ? <FloodOverview scenario={sc} /> : <DroughtOverview scenario={sc} />}

        <div className="plan-layout">
          <nav className="card plan-list" aria-label={t("plan.cascades")}>
            <h2 className="section-title">{t("plan.cascades")}</h2>
            <ul>
              {cascades.map((c) => {
                const status = sc.cascade_plans[c.id]?.solver_status ?? "NOT_NEEDED";
                return (
                  <li key={c.id}>
                    <button type="button" className="plan-list-row" aria-current={c.id === cascadeId} onClick={() => setPicked(c.id)}>
                      <span className="plan-list-name">{c.name_en}</span>
                      <span className="xs muted">
                        {t("plan.cascade.tanks", { n: c.tank_count })} · {t(`plan.status.${status}` as MessageKey)}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </nav>
          {cascade && <CascadeDetail key={`${cascade.id}-${sc.key}`} cascade={cascade} registry={registry.data} scenario={sc} lang={lang} />}
        </div>
      </div>
    </main>
  );
}

function FloodOverview({ scenario }: { scenario: ScenarioPayload }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const m = scenario.metrics;
  const trigger = num(m.trigger_h);
  const heavy = num(m.heavy_rain_start_h);
  const close = num(m.gates_close_h);
  const step = scenario.step_hours;
  const maxAvoided = Math.max(1, ...scenario.timing.map((o) => o.outflow_avoided_m3));
  const markers = [
    trigger !== null ? { index: trigger / step, label: t("time.decision"), color: "var(--brand)" } : null,
    heavy !== null ? { index: heavy / step, label: t("time.heavy"), color: "var(--risk-3)" } : null,
  ].filter((x): x is { index: number; label: string; color: string } => x !== null);
  return (
    <div className="grid-2">
      <section className="card">
        <h2>{t("plan.trigger.title")}</h2>
        <p className="small" style={{ marginTop: 4 }}>
          {t("plan.trigger.body", {
            trigger: trigger !== null ? fmtDateTime(hourIso(scenario, trigger), lang) : "—",
            heavy: heavy !== null ? fmtDateTime(hourIso(scenario, heavy), lang) : "—",
            close: close !== null ? fmtDateTime(hourIso(scenario, close), lang) : "—",
          })}
        </p>
        <RainBars values={scenario.basin_rain_mm} nowIndex={scenario.basin_rain_mm.length} markers={markers} height={70} ariaLabel={t("time.rain", { hours: step })} />
        <div className="xs muted plan-legend">
          {markers.map((mk) => (
            <span key={mk.label}>
              <span className="dot" style={{ background: mk.color }} /> {mk.label}
            </span>
          ))}
          <span>
            <span className="dot" style={{ background: "var(--rain)" }} /> {t("time.rain", { hours: step })}
          </span>
        </div>
      </section>
      <section className="card">
        <h2>{t("plan.timing.title")}</h2>
        <p className="small muted" style={{ marginTop: 4 }}>
          {t("plan.timing.body")}
        </p>
        <div className="bars" role="img" aria-label={t("plan.timing.chart")}>
          {scenario.timing.map((o) => (
            <div key={o.lead_h} className="bar-row">
              <span className="bar-label">{t("plan.timing.lead", { h: o.lead_h })}</span>
              <span className="bar-track">
                <span className="bar-fill" style={{ width: `${(100 * o.outflow_avoided_m3) / maxAvoided}%` }} />
              </span>
              <span className="bar-value tabular">{fmtVolume(o.outflow_avoided_m3, lang)}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

function LiveOverview({ scenario }: { scenario: ScenarioPayload }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const m = scenario.metrics;
  const trigger = num(m.trigger_h);
  const heavy = num(m.heavy_rain_start_h);
  const step = scenario.step_hours;
  const live = scenario.live;
  const markers = [
    trigger !== null ? { index: trigger / step, label: t("time.decision"), color: "var(--brand)" } : null,
    heavy !== null ? { index: heavy / step, label: t("time.heavy"), color: "var(--risk-3)" } : null,
  ].filter((x): x is { index: number; label: string; color: string } => x !== null);
  return (
    <section className="card" data-tour="live-plan">
      <h2>{t("plan.live.title")}</h2>
      <p className="small" style={{ marginTop: 4 }}>
        {trigger === null
          ? t("plan.live.off", { mm: fmtNumber(num(m.basin_peak_24h_mm), lang) })
          : t("plan.live.on", { heavy: heavy !== null ? fmtDateTime(hourIso(scenario, heavy), lang) : "—", start: fmtDateTime(hourIso(scenario, trigger), lang) })}
      </p>
      <RainBars values={scenario.basin_rain_mm} nowIndex={0} markers={markers} height={70} ariaLabel={t("time.forecast", { hours: step })} />
      {live && (
        <p className="xs muted" style={{ margin: "8px 0 0" }}>
          {t("plan.live.updated", {
            time: fmtDateTime(live.updated_utc, lang),
            source: live.forecast_source,
            date: live.radar_pass_utc ? fmtDateTime(live.radar_pass_utc, lang) : "—",
          })}
        </p>
      )}
    </section>
  );
}

function DroughtOverview({ scenario }: { scenario: ScenarioPayload }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const m = scenario.metrics;
  const ha = (v: unknown) => `${fmtNumber(num(v), lang)} ${t("common.ha")}`;
  return (
    <section className="card" data-tour="drought-kpis">
      <p style={{ margin: 0 }}>{t("plan.drought.body")}</p>
      <div className="kpi-grid kpi-row" style={{ marginTop: 14 }}>
        <div className="kpi good">
          <div className="kpi-value">{ha(m.harvested_ha_plan)}</div>
          <div className="kpi-label">{t("kpi.grown")}</div>
          <div className="kpi-sub">{t("kpi.grown.sub", { base: fmtNumber(num(m.harvested_ha_base), lang) })}</div>
        </div>
        <div className="kpi">
          <div className="kpi-value">{ha(m.ofc_ha_plan)}</div>
          <div className="kpi-label">{t("kpi.ofc")}</div>
          <div className="kpi-sub">{t("kpi.ofc.sub")}</div>
        </div>
        <div className="kpi">
          <div className="kpi-value">{fmtNumber(num(m.tanks_reaching_dead_storage_plan), lang)}</div>
          <div className="kpi-label">{t("kpi.dry")}</div>
          <div className="kpi-sub">{t("plan.summary.dry.base", { base: fmtNumber(num(m.tanks_reaching_dead_storage_base), lang) })}</div>
        </div>
        <div className="kpi alert">
          <div className="kpi-value">{ha(m.harvested_ha_naive)}</div>
          <div className="kpi-label">{t("kpi.noplan.harvest")}</div>
          <div className="kpi-sub">
            {t("kpi.noplan.of", { planted: fmtNumber(num(m.planted_ha_naive), lang), dry: fmtNumber(num(m.tanks_reaching_dead_storage_naive), lang) })}
          </div>
        </div>
      </div>
    </section>
  );
}

interface DetailProps {
  cascade: Cascade;
  registry: Registry;
  scenario: ScenarioPayload;
  lang: "en" | "si" | "ta";
}

function CascadeDetail({ cascade, registry, scenario, lang }: DetailProps) {
  const t = useT();
  const [showAll, setShowAll] = useState(false);
  const plan = scenario.cascade_plans[cascade.id];
  const facts = useCascadeFacts(scenario.key, cascade.id);
  const byId = useMemo(() => new Map(registry.tanks.map((x) => [x.id, x])), [registry]);
  const flood = scenario.regime === "maha_cyclone";

  const rows = useMemo(() => {
    const list = cascade.tank_ids.map((id) => ({ tank: byId.get(id)!, data: scenario.tanks[id] }));
    if (flood) {
      return list.sort((a, b) => {
        const fa = a.data as FloodTank;
        const fb = b.data as FloodTank;
        return fb.notch_plan - fa.notch_plan || fa.min_freeboard_base_m - fb.min_freeboard_base_m;
      });
    }
    return list.sort((a, b) => b.tank.params.command_ha - a.tank.params.command_ha);
  }, [cascade, byId, scenario, flood]);
  const visible = showAll ? rows : rows.slice(0, 12);
  const f = facts.data;

  return (
    <section className="card plan-detail" aria-labelledby="cascade-title" data-tour="plan-detail">
      <header className="plan-detail-head">
        <div>
          <h2 id="cascade-title">{cascade.name_en}</h2>
          <p className="small muted" style={{ margin: 0 }}>
            {t("plan.cascade.tanks", { n: cascade.tank_count })} · {fmtNumber(cascade.water_area_ha, lang)} {t("common.ha")}
          </p>
        </div>
        {plan && (
          <span className="chip derived" title={plan.note ?? undefined}>
            {t("plan.solver")}: {t(`plan.status.${plan.solver_status}` as MessageKey)}
          </span>
        )}
      </header>

      {f && (
        <div className="kpi-grid kpi-row">
          {flood ? (
            <>
              <div className={`kpi ${num(f.tanks_reaching_danger_level) ? "alert" : "good"}`}>
                <div className="kpi-value">{fmtNumber(num(f.tanks_reaching_danger_level), lang)}</div>
                <div className="kpi-label">{t("plan.summary.danger")}</div>
              </div>
              <div className="kpi">
                <div className="kpi-value">{hoursLabel(num(f.shortest_warning_h), lang)}</div>
                <div className="kpi-label">{t("plan.summary.warning")}</div>
                {(num(f.tanks_in_danger_before_the_forecast_warning) ?? 0) > 0 && (
                  <div className="kpi-sub">{t("plan.summary.before", { n: fmtNumber(num(f.tanks_in_danger_before_the_forecast_warning), lang) })}</div>
                )}
              </div>
              <div className="kpi">
                <div className="kpi-value">{fmtVolume(num((f.outflow_from_cascade_m3 as Record<string, number> | undefined)?.with_plan), lang)}</div>
                <div className="kpi-label">{t("plan.summary.outflow")}</div>
                <div className="kpi-sub">
                  {t("mode.base")}: {fmtVolume(num((f.outflow_from_cascade_m3 as Record<string, number> | undefined)?.without_plan), lang)}
                </div>
              </div>
            </>
          ) : (
            <>
              <div className="kpi good">
                <div className="kpi-value">
                  {fmtNumber(num((f.planted_ha as Record<string, number> | undefined)?.plan_total), lang)} {t("common.ha")}
                </div>
                <div className="kpi-label">{t("plan.summary.planted")}</div>
                <div className="kpi-sub">{t("plan.summary.planted.base", { base: fmtNumber(num((f.planted_ha as Record<string, number> | undefined)?.conventional_paddy), lang) })}</div>
              </div>
              <div className="kpi">
                <div className="kpi-value">{fmtNumber(num((f.tanks_running_dry as Record<string, number> | undefined)?.plan), lang)}</div>
                <div className="kpi-label">{t("plan.summary.dry")}</div>
                <div className="kpi-sub">{t("plan.summary.dry.base", { base: fmtNumber(num((f.tanks_running_dry as Record<string, number> | undefined)?.conventional), lang) })}</div>
              </div>
            </>
          )}
        </div>
      )}

      <Explain scenario={scenario.key} cascadeId={cascade.id} />

      <ProfileCard cascade={cascade} registry={registry} scenario={scenario} lang={lang} />

      <div>
        <h3>{t("plan.actions")}</h3>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">{t("plan.col.tank")}</th>
                <th scope="col">{t("plan.col.action")}</th>
                <th scope="col">{t("plan.col.outcome")}</th>
              </tr>
            </thead>
            <tbody>
              {visible.map(({ tank, data }) => (
                <tr key={tank.id}>
                  <td>
                    <strong>{tankName(tank, lang)}</strong>
                    <div className="xs muted">{t(`tank.class.${tank.size_class}` as MessageKey)}</div>
                  </td>
                  <td>{actionText(t, tank.params.sluice_notches, data)}</td>
                  <td>{outcomeText(t, scenario, data, lang)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {rows.length > visible.length && (
          <button type="button" className="btn btn-sm" style={{ marginTop: 8 }} onClick={() => setShowAll(true)}>
            {t("plan.more", { n: rows.length })}
          </button>
        )}
      </div>

      <ApprovalBox scenario={scenario.key} cascadeId={cascade.id} />
    </section>
  );
}

function ProfileCard({ cascade, registry, scenario, lang }: DetailProps) {
  const t = useT();
  const chain = useMemo(() => chainForCascade(registry, cascade), [registry, cascade]);
  const flood = scenario.regime === "maha_cyclone";
  const [idx, setIdx] = useState(() => (flood ? peakIndex(scenario) : scenario.time.length - 1));
  if (chain.length < 2) return null;
  return (
    <div>
      <h3>{t("plan.profile.title")}</h3>
      <p className="small muted" style={{ margin: "0 0 6px" }}>
        {t("plan.profile.body")}
      </p>
      <CascadeProfile registry={registry} scenario={scenario} chain={chain} idx={idx} mode="plan" lang={lang} />
      <div className="profile-controls">
        <label className="sr-only" htmlFor="profile-time">
          {t("profile.time")}
        </label>
        <input id="profile-time" type="range" min={0} max={scenario.time.length - 1} value={idx} onChange={(e) => setIdx(Number(e.target.value))} />
        <span className="small tabular">{fmtDateTime(scenario.time[idx] ?? scenario.start, lang)}</span>
      </div>
    </div>
  );
}

type TFn = ReturnType<typeof useT>;

function actionText(t: TFn, maxNotch: number, data: FloodTank | DroughtTank) {
  if (isFlood(data)) {
    if (data.notch_plan > 0) return t("plan.action.gate", { n: data.notch_plan, max: maxNotch });
    if (data.first_critical_h_plan !== null) return t("plan.action.warn");
    return <span className="muted">{t("plan.action.none")}</span>;
  }
  return t("plan.action.bethma", { pct: Math.round(data.bethma_fraction * 100), ofc: Math.round(data.ofc_ha) });
}

function outcomeText(t: TFn, scenario: ScenarioPayload, data: FloodTank | DroughtTank, lang: "en" | "si" | "ta") {
  if (isFlood(data)) {
    return data.first_critical_h_plan !== null ? (
      <span className="pill r3">{t("plan.outcome.critical", { time: fmtDateTime(hourIso(scenario, data.first_critical_h_plan), lang) })}</span>
    ) : (
      <span className="pill r0">{t("plan.outcome.safe")}</span>
    );
  }
  return data.plan.dead_storage_day !== null ? (
    <span className="pill r2">{t("plan.outcome.dry", { day: fmtNumber(data.plan.dead_storage_day, lang) })}</span>
  ) : (
    <span className="pill r0">{t("plan.outcome.keeps")}</span>
  );
}

function Explain({ scenario, cascadeId }: { scenario: string; cascadeId: string }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const touring = useUi((s) => s.tourStep !== null);
  const [asked, setAsked] = useState(touring);
  const q = useQuery({
    queryKey: ["explain", scenario, cascadeId, lang],
    queryFn: () => getJson<Explanation>(`/api/explain?scenario=${scenario}&cascade=${cascadeId}&lang=${lang}`),
    enabled: asked,
    staleTime: scenario === "live" ? LIVE_STALE_MS : Infinity, // Live mode is rebuilt every few hours
    retry: 0,
  });
  if (!asked) {
    return (
      <button type="button" className="btn" onClick={() => setAsked(true)}>
        <Sparkles size={16} aria-hidden="true" /> {t("plan.explain")}
      </button>
    );
  }
  return (
    <div className="callout" aria-live="polite">
      {q.isLoading && <span className="muted">{t("plan.explain.loading")}</span>}
      {q.error && <span>{t("common.error", { message: q.error.message })}</span>}
      {q.data && (
        <>
          <p style={{ margin: 0 }}>{q.data.text}</p>
          <p className="brief-src">
            <Sparkles size={13} aria-hidden="true" /> {t("plan.explain.by", { model: q.data.model })}
          </p>
        </>
      )}
    </div>
  );
}

function ApprovalBox({ scenario, cascadeId }: { scenario: string; cascadeId: string }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const qc = useQueryClient();
  const approvals = useApprovals(scenario);
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const mine = (approvals.data?.approvals ?? []).filter((a) => a.cascade_id === cascadeId);
  const approve = useMutation({
    mutationFn: () => postJson<Approval>("/api/approvals", { scenario, cascade_id: cascadeId, name: name.trim(), role: role.trim() }),
    onSuccess: () => {
      setName("");
      setRole("");
      void qc.invalidateQueries({ queryKey: ["approvals", scenario] });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim().length >= 2) approve.mutate();
  };
  return (
    <div className="approval">
      <h3>{t("plan.approve")}</h3>
      <p className="small muted" style={{ margin: "0 0 10px" }}>
        {t("plan.approve.note")}
      </p>
      <form className="approval-form" onSubmit={submit}>
        <label className="sr-only" htmlFor="approver-name">
          {t("plan.approve.name")}
        </label>
        <input id="approver-name" className="input" placeholder={t("plan.approve.name")} value={name} onChange={(e) => setName(e.target.value)} minLength={2} maxLength={80} required />
        <label className="sr-only" htmlFor="approver-role">
          {t("plan.approve.role")}
        </label>
        <input id="approver-role" className="input" placeholder={t("plan.approve.role")} value={role} onChange={(e) => setRole(e.target.value)} maxLength={80} />
        <button type="submit" className="btn btn-primary" disabled={approve.isPending || name.trim().length < 2}>
          <CheckCircle2 size={16} aria-hidden="true" /> {t("plan.approve")}
        </button>
      </form>
      {approve.error && <p className="small" style={{ color: "var(--risk-3)" }}>{t("common.error", { message: approve.error.message })}</p>}
      <ul className="approval-list">
        {mine.length === 0 ? (
          <li className="small muted">{t("plan.approved.none")}</li>
        ) : (
          mine.map((a) => (
            <li key={`${a.at_utc}-${a.name}`} className="small">
              <CheckCircle2 size={14} aria-hidden="true" style={{ color: "var(--risk-0)", verticalAlign: "-2px" }} />{" "}
              {t("plan.approved", { name: a.role ? `${a.name}, ${a.role}` : a.name })} · <span className="muted">{fmtDateTime(a.at_utc, lang)}</span>
            </li>
          ))
        )}
      </ul>
    </div>
  );
}
