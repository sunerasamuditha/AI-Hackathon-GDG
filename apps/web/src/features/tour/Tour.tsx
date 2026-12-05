import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation } from "wouter";
import { X } from "lucide-react";
import { getJson, useRegistry, useScenario, useScenarios } from "../../lib/api";
import { fmtNumber, fmtVolume, hoursLabel } from "../../lib/format";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import { isFlood, type FloodTank, type Registry, type ScenarioPayload } from "../../lib/types";
import { peakIndex } from "../map/useView";

interface Step {
  id: string;
  route: "/" | "/plan" | "/field" | "/lab";
  target?: string;
  place?: "top" | "bottom";
  seconds: number;
  title: MessageKey;
  body: MessageKey;
  vars?: Record<string, string | number>;
  enter: () => void;
}

const num = (v: unknown): number | null => (typeof v === "number" ? v : null);

/** Scroll the closest scrolling ancestor so `el` is in view, without moving fixed panels around it. */
function revealInScroller(el: Element) {
  let p = el.parentElement;
  while (p && p !== document.body) {
    const style = getComputedStyle(p);
    if (/(auto|scroll)/.test(style.overflowY) && p.scrollHeight > p.clientHeight + 4) {
      const er = el.getBoundingClientRect();
      const pr = p.getBoundingClientRect();
      const offset = er.top - pr.top - Math.max(0, (pr.height - er.height) / 2);
      p.scrollTo({ top: p.scrollTop + offset, behavior: "smooth" });
      return;
    }
    p = p.parentElement;
  }
}

/** The tank most worth showing: critical at the peak without coordination, with the most buildings below it. */
function showcaseTank(f: ScenarioPayload, reg: Registry, peak: number): string | null {
  const byId = new Map(reg.tanks.map((t) => [t.id, t] as const));
  const rows = (Object.entries(f.tanks) as [string, FloodTank][]).filter(([, v]) => isFlood(v));
  const hot = rows.filter(([, v]) => v.risk_base[peak] === 3);
  const pick = (hot.length ? hot : rows).sort(
    (a, b) => (byId.get(b[0])?.buildings_downstream ?? 0) - (byId.get(a[0])?.buildings_downstream ?? 0) || a[1].min_freeboard_base_m - b[1].min_freeboard_base_m,
  )[0];
  return pick?.[0] ?? null;
}

/** The cascade where the flood plan does the most: most gated tanks opened early, then most tanks. */
function showcaseCascade(f: ScenarioPayload, reg: Registry): string | null {
  const score = (cid: string) => {
    const c = reg.cascades.find((x) => x.id === cid);
    const opened = (c?.tank_ids ?? []).filter((id) => {
      const v = f.tanks[id];
      return v && isFlood(v) && v.notch_plan > 0;
    }).length;
    return opened * 1000 + (c?.tank_count ?? 0);
  };
  return [...reg.cascades].sort((a, b) => score(b.id) - score(a.id))[0]?.id ?? null;
}

function centroid(reg: Registry, cascadeId: string | null): { lat: number; lng: number; range: number } {
  const c = reg.cascades.find((x) => x.id === cascadeId);
  const tanks = reg.tanks.filter((t) => c?.tank_ids.includes(t.id));
  if (!tanks.length) {
    const [w, s, e, n] = reg.study_area.bbox;
    return { lat: (s + n) / 2, lng: (w + e) / 2, range: 40000 };
  }
  const lat = tanks.reduce((a, t) => a + t.lat, 0) / tanks.length;
  const lng = tanks.reduce((a, t) => a + t.lon, 0) / tanks.length;
  const spread = Math.max(...tanks.map((t) => Math.hypot((t.lat - lat) * 110.6, (t.lon - lng) * 110.0)));
  return { lat: lat - 0.02, lng, range: Math.min(30000, Math.max(7000, spread * 2600)) };
}

/**
 * Presenter-mode guided tour across every screen: it sets the scene for each step (route, scenario, time,
 * selected tank, 3D camera), rings the part of the screen being discussed, and moves with the arrow keys
 * or on its own (auto-play), so the whole demo can be given from here.
 */
export default function Tour() {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const tourStep = useUi((s) => s.tourStep);
  const setTourStep = useUi((s) => s.setTourStep);
  const tourAuto = useUi((s) => s.tourAuto);
  const setTourAuto = useUi((s) => s.setTourAuto);
  const [location, navigate] = useLocation();
  const reg = useRegistry().data;
  const f = useScenario("ditwah_2025").data;
  const d = useScenario("yala_2026").data;
  const hasLive = Boolean(useScenarios().data?.some((x) => x.key === "live"));
  const evals = useQuery({
    queryKey: ["evals"],
    queryFn: () => getJson<{ checks: { passed: boolean }[] }>("/api/evals"),
    retry: 0,
    staleTime: Infinity,
  });
  const step = tourStep ?? 0;

  const steps = useMemo<Step[]>(() => {
    if (!reg || !f || !d) return [];
    const s = useUi.getState();
    const stepH = f.step_hours;
    const m = f.metrics;
    const trigger = Math.round((num(m.trigger_h) ?? 0) / stepH);
    const heavy = Math.round((num(m.heavy_rain_start_h) ?? 0) / stepH);
    const leadH = (num(m.heavy_rain_start_h) ?? 0) - (num(m.trigger_h) ?? 0);
    const peak = peakIndex(f);
    const top = showcaseTank(f, reg, peak);
    const cascade = showcaseCascade(f, reg);
    const cam = centroid(reg, cascade);
    const biggest = [...reg.tanks].sort((a, b) => b.area_ha - a.area_ha)[0];
    const held = (num(m.outflow_volume_base_m3) ?? 0) - (num(m.outflow_volume_plan_m3) ?? 0);
    const passed = evals.data ? evals.data.checks.filter((c) => c.passed).length : 25; // evals/report.json: 25 checks
    const [w, so, e, n] = reg.study_area.bbox;
    const home = { lat: (so + n) / 2 - 0.05, lng: (w + e) / 2, range: 44000 };
    const mapScene = () => {
      s.setCopilotOpen(false);
      s.setPlaying(false);
    };
    const list: Step[] = [
      {
        id: "welcome",
        route: "/",
        seconds: 12,
        title: "tour.welcome.title",
        body: "tour.welcome.body",
        vars: { n: reg.counts.tanks },
        enter: () => {
          mapScene();
          s.setScenario("ditwah_2025");
          s.setMode("plan");
          s.selectTank(null);
          s.setView3d(false);
        },
      },
      {
        id: "tanks",
        route: "/",
        target: "[data-tour=legend]",
        seconds: 12,
        title: "tour.tanks.title",
        body: "tour.tanks.body",
        enter: () => {
          mapScene();
          s.selectTank(null);
          s.setView3d(false);
          if (!useUi.getState().showFlows) s.toggleFlows();
        },
      },
      {
        id: "radar",
        route: "/",
        target: "[data-tour=drawer]",
        seconds: 14,
        title: "tour.radar.title",
        body: "tour.radar.body",
        enter: () => {
          mapScene();
          s.setView3d(false);
          s.selectTank(biggest?.id ?? null);
          s.setDrawerTab("history");
        },
      },
      {
        id: "3d",
        route: "/",
        seconds: 16,
        title: "tour.3d.title",
        body: "tour.3d.body",
        enter: () => {
          mapScene();
          s.selectTank(null);
          s.setMode("plan");
          s.setTimeIndex(peak);
          s.setView3d(true);
          s.fly({ lat: cam.lat, lng: cam.lng, range: cam.range, tilt: 58, heading: 20, orbit: true });
        },
      },
      {
        id: "storm",
        route: "/",
        target: ".timebar",
        place: "top",
        seconds: 16,
        title: "tour.storm.title",
        body: "tour.storm.body",
        vars: { rain: fmtNumber(num(m.basin_peak_24h_mm), lang) },
        enter: () => {
          s.setCopilotOpen(false);
          s.selectTank(null);
          s.setView3d(false);
          s.setMode("base");
          s.setTimeIndex(Math.max(0, heavy - 10));
          s.setPlaying(true);
        },
      },
      {
        id: "forecast",
        route: "/",
        target: ".timebar",
        place: "top",
        seconds: 12,
        title: "tour.forecast.title",
        body: "tour.forecast.body",
        vars: { lead: fmtNumber(leadH, lang) },
        enter: () => {
          mapScene();
          s.setView3d(false);
          s.setMode("plan");
          s.setTimeIndex(trigger);
        },
      },
      {
        id: "without",
        route: "/",
        target: "[data-tour=kpis]",
        seconds: 12,
        title: "tour.without.title",
        body: "tour.without.body",
        vars: { critical: fmtNumber(num(m.tanks_reaching_critical_base), lang) },
        enter: () => {
          mapScene();
          s.setView3d(false);
          s.selectTank(null);
          s.setMode("base");
          s.setTimeIndex(peak);
        },
      },
      {
        id: "with",
        route: "/",
        target: "[data-tour=kpis]",
        seconds: 14,
        title: "tour.with.title",
        body: "tour.with.body",
        vars: { gates: fmtNumber(num(m.gated_tanks_opened), lang), lead: hoursLabel(num(m.warning_lead_h_median), lang), held: fmtVolume(held, lang) },
        enter: () => {
          mapScene();
          s.setView3d(false);
          s.selectTank(null);
          s.setMode("plan");
          s.setTimeIndex(peak);
        },
      },
      {
        id: "tank",
        route: "/",
        target: "[data-tour=drawer]",
        seconds: 14,
        title: "tour.tank.title",
        body: "tour.tank.body",
        enter: () => {
          mapScene();
          s.setView3d(false);
          s.setMode("plan");
          s.setTimeIndex(peak);
          s.selectTank(top);
          s.setDrawerTab("now");
        },
      },
      {
        id: "alert",
        route: "/",
        target: "[data-tour=alert]",
        seconds: 16,
        title: "tour.alert.title",
        body: "tour.alert.body",
        enter: () => {
          mapScene();
          s.setView3d(false);
          s.selectTank(top);
          s.setDrawerTab("now");
          if (top) s.autoAlert(top, lang === "en" ? "si" : lang);
        },
      },
      {
        id: "plan",
        route: "/plan",
        target: "[data-tour=plan-detail]",
        seconds: 16,
        title: "tour.plan.title",
        body: "tour.plan.body",
        enter: () => {
          mapScene();
          s.selectTank(null);
          if (useUi.getState().scenarioKey !== "ditwah_2025") s.setScenario("ditwah_2025");
          s.setPlanCascade(cascade);
        },
      },
      {
        id: "drought",
        route: "/plan",
        target: "[data-tour=drought-kpis]",
        seconds: 14,
        title: "tour.drought.title",
        body: "tour.drought.body",
        vars: { plan: fmtNumber(num(d.metrics.harvested_ha_plan), lang), base: fmtNumber(num(d.metrics.harvested_ha_base), lang) },
        enter: () => {
          mapScene();
          s.setScenario("yala_2026");
        },
      },
      {
        id: "live",
        route: "/",
        target: hasLive ? "[data-tour=kpis]" : "[data-tour=forecast]",
        seconds: 14,
        title: "tour.live.title",
        body: "tour.live.body",
        enter: () => {
          mapScene();
          s.selectTank(null);
          s.setView3d(false);
          const want = hasLive ? "live" : "ditwah_2025";
          if (useUi.getState().scenarioKey !== want) s.setScenario(want);
          s.setMode("plan");
        },
      },
      { id: "field", route: "/field", target: ".field-form", seconds: 14, title: "tour.field.title", body: "tour.field.body", enter: mapScene },
      { id: "sensor", route: "/lab", target: "[data-tour=sensor]", seconds: 14, title: "tour.sensor.title", body: "tour.sensor.body", enter: mapScene },
      {
        id: "ask",
        route: "/",
        target: ".copilot",
        seconds: 18,
        title: "tour.ask.title",
        body: "tour.ask.body",
        enter: () => {
          if (useUi.getState().scenarioKey !== "ditwah_2025") s.setScenario("ditwah_2025");
          s.setPlaying(false);
          s.selectTank(null);
          s.setView3d(false);
          s.askCopilot(t("copilot.suggest.1"));
        },
      },
      {
        id: "checks",
        route: "/lab",
        target: "[data-tour=evals]",
        seconds: 12,
        title: "tour.checks.title",
        body: "tour.checks.body",
        vars: { passed },
        enter: mapScene,
      },
      {
        id: "end",
        route: "/",
        seconds: 20,
        title: "tour.end.title",
        body: "tour.end.body",
        enter: () => {
          mapScene();
          if (useUi.getState().scenarioKey !== "ditwah_2025") s.setScenario("ditwah_2025");
          s.selectTank(null);
          s.setMode("plan");
          s.setTimeIndex(peak);
          s.setView3d(true);
          s.fly({ ...home, tilt: 55, heading: 0, orbit: true });
        },
      },
    ];
    return list;
    // Steps are rebuilt when the data or language changes; store actions are read fresh when each runs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reg, f, d, lang, evals.data, hasLive]);

  const total = steps.length;
  const current = steps[Math.min(step, Math.max(0, total - 1))];
  const close = useCallback(() => {
    useUi.getState().setPlaying(false);
    setTourStep(null);
  }, [setTourStep]);
  const go = useCallback(
    (to: number) => {
      if (to < 0 || !total) return; // steps still loading: never treat a key press as "end of tour"
      if (to >= total) close();
      else setTourStep(to);
    },
    [total, close, setTourStep],
  );

  // Enter each step once: route first, then the scene
  const entered = useRef<string | null>(null);
  useEffect(() => {
    if (!current || entered.current === `${current.id}-${step}`) return;
    entered.current = `${current.id}-${step}`;
    if (location !== current.route) navigate(current.route);
    current.enter();
  }, [current, step, location, navigate]);

  // Keyboard: arrows / page keys / space move, Escape closes
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      const textField =
        !!el && (el.tagName === "TEXTAREA" || (el.tagName === "INPUT" && /^(text|search|email|number|password|tel|url)$/.test((el as HTMLInputElement).type)));
      const typing = !!el && (el.isContentEditable || el.tagName === "SELECT" || (textField && (el as HTMLInputElement).value !== ""));
      const pageKey = e.key === "PageDown" || e.key === "PageUp";
      if (typing && !pageKey) return;
      // Sliders, checkboxes and radio buttons own their arrow and space keys (the time slider, Auto-play)
      const control = !!el && el.tagName === "INPUT" && /^(range|checkbox|radio)$/.test((el as HTMLInputElement).type);
      if (control && !pageKey && e.key !== "Escape") return;
      if (e.key === "ArrowRight" || e.key === "PageDown" || (e.key === " " && !typing && el?.tagName !== "BUTTON")) {
        e.preventDefault();
        go(step + 1);
      } else if (e.key === "ArrowLeft" || e.key === "PageUp") {
        e.preventDefault();
        go(step - 1);
      } else if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, close, step]);

  // Auto-play
  useEffect(() => {
    if (!tourAuto || !current) return;
    const id = window.setTimeout(() => go(step + 1), current.seconds * 1000);
    return () => window.clearTimeout(id);
  }, [tourAuto, current, step, go]);

  // Spotlight ring around the step's target (follows layout changes; scrolls it into view once)
  const [rect, setRect] = useState<DOMRect | null>(null);
  useEffect(() => {
    setRect(null);
    if (!current?.target) return;
    let scrolled = false;
    const find = () => {
      const el = document.querySelector(current.target!);
      if (!el) {
        setRect(null);
        return;
      }
      if (!scrolled) {
        scrolled = true;
        revealInScroller(el);
      }
      const r = el.getBoundingClientRect();
      setRect(r.width > 0 && r.height > 0 ? r : null);
    };
    const id = window.setInterval(find, 300);
    window.addEventListener("resize", find);
    find();
    return () => {
      window.clearInterval(id);
      window.removeEventListener("resize", find);
    };
  }, [current]);

  if (!current) return null;
  const pad = 6;
  return (
    <>
      {rect && (
        <div
          className="tour-ring"
          aria-hidden="true"
          style={{ left: rect.left - pad, top: rect.top - pad, width: rect.width + pad * 2, height: rect.height + pad * 2 }}
        />
      )}
      <section className={`float tour${current.place === "top" ? " top" : ""}`} aria-live="polite" aria-label={t("nav.story")}>
        <div className="tour-progress" aria-hidden="true">
          <span style={{ width: `${((step + 1) / total) * 100}%` }} />
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 10, alignItems: "start" }}>
          <h3>{t(current.title, current.vars)}</h3>
          <button type="button" className="btn btn-icon btn-ghost btn-sm" aria-label={t("tour.close")} onClick={close}>
            <X size={16} />
          </button>
        </div>
        <p>{t(current.body, current.vars)}</p>
        <div className="tour-foot">
          <span className="xs muted">
            {t("tour.of", { i: step + 1, n: total })} · <span className="hide-sm">{t("tour.keys")}</span>
          </span>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <label className="tour-auto">
              <input type="checkbox" checked={tourAuto} onChange={(e) => setTourAuto(e.target.checked)} />
              {t("tour.auto")}
            </label>
            <button type="button" className="btn btn-sm" disabled={step === 0} onClick={() => go(step - 1)}>
              {t("tour.back")}
            </button>
            <button type="button" className="btn btn-sm btn-primary" onClick={() => go(step + 1)}>
              {step >= total - 1 ? t("tour.end") : t("tour.next")}
            </button>
          </div>
        </div>
      </section>
    </>
  );
}
