import { CloudRain } from "lucide-react";
import { useForecast } from "../../lib/api";
import { fmtDateTime, fmtNumber } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { Lang } from "../../lib/types";

const LOCALES: Record<Lang, string> = { en: "en-LK", si: "si-LK", ta: "ta-LK" };

/** Live 10-day rainfall over the basin (Google Weather API) and whether the flood plan would start today. */
export function ForecastCard() {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const q = useForecast(true);
  if (q.isLoading) return null;
  if (q.error || !q.data || q.data.points.length === 0) {
    return <p className="xs muted">{t("forecast.unavailable")}</p>;
  }
  const pts = q.data.points;
  const n = Math.min(...pts.map((p) => p.hours.length));
  const mean = Array.from({ length: n }, (_, i) => pts.reduce((s, p) => s + p.hours[i].rain_mm, 0) / pts.length);
  const days = Array.from({ length: Math.floor(n / 24) }, (_, d) => ({
    start: pts[0].hours[d * 24].time,
    mm: mean.slice(d * 24, d * 24 + 24).reduce((a, b) => a + b, 0),
  }));
  const max = Math.max(10, ...days.map((d) => d.mm));
  const next72 = mean.slice(0, 72).reduce((a, b) => a + b, 0);
  const trig = q.data.trigger;
  const weekday = new Intl.DateTimeFormat(LOCALES[lang], { weekday: "short", timeZone: "Asia/Colombo" });
  const status = !trig?.available
    ? null
    : trig.heavy_rain_start
      ? trig.active_now
        ? t("forecast.active", { time: fmtDateTime(trig.heavy_rain_start, lang) })
        : t("forecast.soon", { time: fmtDateTime(trig.heavy_rain_start, lang), start: fmtDateTime(trig.plan_start ?? trig.heavy_rain_start, lang) })
      : t("forecast.quiet", { mm: fmtNumber(trig.threshold_mm_24h, lang) });
  return (
    <section className="forecast" aria-labelledby="forecast-title">
      <h2 id="forecast-title" className="section-title">
        <CloudRain size={13} aria-hidden="true" style={{ verticalAlign: "-2px" }} /> {t("forecast.title")}
      </h2>
      <div className="forecast-bars" role="img" aria-label={t("forecast.next72", { mm: fmtNumber(next72, lang) })}>
        {days.map((d) => (
          <div key={d.start} className="forecast-day" title={`${fmtNumber(d.mm, lang, 1)} mm`}>
            <span className="forecast-bar" style={{ height: `${Math.max(3, (d.mm / max) * 100)}%`, background: d.mm >= (trig?.threshold_mm_24h ?? 80) ? "var(--risk-3)" : "var(--rain)" }} />
            <span className="forecast-label">{weekday.format(new Date(d.start))}</span>
          </div>
        ))}
      </div>
      <p className="small" style={{ margin: "8px 0 0" }}>
        <strong>{t("forecast.next72", { mm: fmtNumber(next72, lang) })}</strong>
        {trig?.max_24h_mm !== undefined && <span className="muted"> · {t("forecast.peak", { mm: fmtNumber(trig.max_24h_mm, lang) })}</span>}
      </p>
      {status && <p className={`small ${trig?.heavy_rain_start ? "callout warn" : "muted"}`} style={{ margin: "6px 0 0" }}>{status}</p>}
      <p className="xs muted" style={{ margin: "4px 0 0" }}>
        {t("forecast.by")}
      </p>
    </section>
  );
}
