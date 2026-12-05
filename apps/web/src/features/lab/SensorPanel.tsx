import { Cpu } from "lucide-react";
import { liveSensors, useEdgeReadings, useRegistry } from "../../lib/api";
import { fmtNumber, fmtTime, tankName } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { SensorReading } from "../../lib/types";

/** Live readings from the signed tank sensor (ESP32 node or its simulator), polled every few seconds. */
export function SensorPanel() {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const edge = useEdgeReadings(true);
  const registry = useRegistry();
  const live = liveSensors(edge.data);
  const latest = edge.data?.readings[0];
  const tankId = live[0]?.tank_id ?? latest?.tank_id;
  const tank = registry.data?.tanks.find((x) => x.id === tankId);
  const series = (edge.data?.readings ?? []).filter((r) => r.tank_id === tankId).slice(0, 80).reverse();
  const isLive = live.length > 0;
  const level = latest ? (latest.kalman_level_m ?? latest.water_level_m) : null;
  const trend = latest?.kalman_trend_m_per_hr ?? 0;
  const trendText =
    Math.abs(trend) < 0.005
      ? t("sensor.steady")
      : trend > 0
        ? t("sensor.rising", { v: fmtNumber(trend * 100, lang, 1) })
        : t("sensor.falling", { v: fmtNumber(-trend * 100, lang, 1) });

  return (
    <section className="card" data-tour="sensor" aria-labelledby="sensor-title">
      <div className="sensor-head">
        <Cpu size={20} aria-hidden="true" className="pipeline-icon" />
        <h2 id="sensor-title" style={{ margin: 0 }}>
          {t("sensor.title")}
        </h2>
        {latest && (
          <span className={`live-pill${isLive ? "" : " stale"}`}>
            <i /> {isLive ? t("sensor.live") : t("sensor.stale", { time: latest.received_utc ? fmtTime(latest.received_utc, lang) : "—" })}
          </span>
        )}
      </div>
      <p className="small" style={{ marginTop: 8 }}>
        {t("sensor.body")}
      </p>
      {latest && level !== null ? (
        <div className="grid-2" style={{ alignItems: "center" }}>
          <div className="kpi-grid">
            <div className="kpi">
              <div className="kpi-value">
                {fmtNumber(level, lang, 2)}
                <span className="kpi-unit">m</span>
              </div>
              <div className="kpi-label">{t("sensor.filtered")}</div>
              <div className="kpi-sub">{tank ? tankName(tank, lang) : latest.tank_id}</div>
            </div>
            <div className="kpi">
              <div className="kpi-value" style={{ fontSize: 17 }}>
                {trendText}
              </div>
              <div className="kpi-label">{t("sensor.trend")}</div>
              <div className="kpi-sub">
                {t("sensor.device", { id: latest.device_id })} · {t("sensor.readings", { n: fmtNumber(series.length, lang) })}
              </div>
            </div>
          </div>
          <SensorChart series={series} label={t("sensor.chart")} raw={t("sensor.raw")} filtered={t("sensor.kalman")} />
        </div>
      ) : (
        <div className="callout">{t("sensor.waiting")}</div>
      )}
      <div className="grid-2" style={{ marginTop: 12 }}>
        <div>
          <h3 className="section-title">{t("sensor.hardware")}</h3>
          <p className="small" style={{ margin: 0 }}>
            {t("sensor.hardware.body")}
          </p>
        </div>
        <div>
          <p className="small" style={{ margin: 0 }}>
            {t("sensor.simulator")}
          </p>
          <pre className="code">{`EDGE_HMAC_SECRET=… uv run python scripts/edge_simulator.py \\
  --url ${window.location.origin} --tank ${tankId ?? "way-195256689"}`}</pre>
        </div>
      </div>
    </section>
  );
}

function SensorChart({ series, label, raw, filtered }: { series: SensorReading[]; label: string; raw: string; filtered: string }) {
  if (series.length < 2) return null;
  const W = 420;
  const H = 150;
  const values = series.flatMap((r) => [r.water_level_m, r.kalman_level_m ?? r.water_level_m]);
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = Math.max(0.05, hi - lo);
  const x = (i: number) => 30 + (i / (series.length - 1)) * (W - 40);
  const y = (v: number) => 12 + (1 - (v - lo) / span) * (H - 34);
  const line = series.map((r, i) => `${x(i)},${y(r.kalman_level_m ?? r.water_level_m)}`).join(" ");
  return (
    <figure style={{ margin: 0 }}>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
        <line className="grid" x1={30} x2={W - 10} y1={y(hi)} y2={y(hi)} />
        <line className="grid" x1={30} x2={W - 10} y1={y(lo)} y2={y(lo)} />
        <text x={0} y={y(hi) + 4}>{hi.toFixed(2)}</text>
        <text x={0} y={y(lo) + 4}>{lo.toFixed(2)}</text>
        {series.map((r, i) => (
          <circle key={r.seq_no} cx={x(i)} cy={y(r.water_level_m)} r={2.2} fill="var(--base)" opacity={0.75} />
        ))}
        <polyline points={line} fill="none" stroke="var(--plan)" strokeWidth={2.4} />
      </svg>
      <figcaption className="xs muted" style={{ display: "flex", gap: 14 }}>
        <span>
          <span className="dot" style={{ background: "var(--base)" }} /> {raw}
        </span>
        <span>
          <span className="dot" style={{ background: "var(--plan)" }} /> {filtered}
        </span>
      </figcaption>
    </figure>
  );
}
