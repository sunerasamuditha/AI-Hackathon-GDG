import { useId } from "react";

interface SeriesChartProps {
  plan: number[];
  base?: number[];
  nowIndex?: number;
  height?: number;
  yMax?: number;
  refLines?: { value: number; label: string }[];
  ariaLabel: string;
  planLabel: string;
  baseLabel?: string;
  unit?: string;
}

/** Two-line time series (with plan / without coordination) drawn to scale with a "now" marker. */
export function SeriesChart({ plan, base, nowIndex, height = 150, yMax, refLines = [], ariaLabel, planLabel, baseLabel, unit = "%" }: SeriesChartProps) {
  const gradId = useId();
  const w = 360;
  const pad = { l: 34, r: 8, t: 10, b: 20 };
  const n = Math.max(plan.length, base?.length ?? 0);
  const maxV = yMax ?? Math.max(100, ...plan, ...(base ?? []));
  const x = (i: number) => pad.l + (i / Math.max(1, n - 1)) * (w - pad.l - pad.r);
  const y = (v: number) => pad.t + (1 - Math.min(v, maxV) / maxV) * (height - pad.t - pad.b);
  const path = (s: number[]) => s.map((v, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const ticks = [0, 0.5, 1].map((f) => Math.round(maxV * f));
  return (
    <figure style={{ margin: 0 }}>
      <svg className="chart" viewBox={`0 0 ${w} ${height}`} role="img" aria-label={ariaLabel}>
        <defs>
          <linearGradient id={gradId} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="var(--plan)" stopOpacity="0.28" />
            <stop offset="1" stopColor="var(--plan)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {ticks.map((tv) => (
          <g key={tv}>
            <line className="grid" x1={pad.l} x2={w - pad.r} y1={y(tv)} y2={y(tv)} />
            <text x={pad.l - 6} y={y(tv) + 4} textAnchor="end">
              {tv}
              {unit}
            </text>
          </g>
        ))}
        {refLines.map((r) => (
          <g key={r.label}>
            <line x1={pad.l} x2={w - pad.r} y1={y(r.value)} y2={y(r.value)} stroke="var(--risk-3)" strokeDasharray="4 4" strokeWidth="1" />
            <text x={w - pad.r} y={y(r.value) - 4} textAnchor="end" style={{ fill: "var(--risk-3)" }}>
              {r.label}
            </text>
          </g>
        ))}
        {plan.length > 1 && <path d={`${path(plan)}L${x(plan.length - 1)},${y(0)}L${x(0)},${y(0)}Z`} fill={`url(#${gradId})`} />}
        {base && base.length > 1 && <path d={path(base)} fill="none" stroke="var(--base)" strokeWidth="1.8" strokeDasharray="5 4" />}
        {plan.length > 1 && <path d={path(plan)} fill="none" stroke="var(--plan)" strokeWidth="2.2" />}
        {nowIndex !== undefined && n > 1 && <line className="now" x1={x(nowIndex)} x2={x(nowIndex)} y1={pad.t} y2={height - pad.b} />}
      </svg>
      <figcaption className="xs muted" style={{ display: "flex", gap: 14, marginTop: 4 }}>
        <span>
          <span className="dot" style={{ background: "var(--plan)" }} /> {planLabel}
        </span>
        {base && baseLabel && (
          <span>
            <span className="dot" style={{ background: "var(--base)" }} /> {baseLabel}
          </span>
        )}
      </figcaption>
    </figure>
  );
}

interface RainBarsProps {
  values: number[];
  nowIndex: number;
  markers?: { index: number; label: string; color: string }[];
  height?: number;
  ariaLabel: string;
}

/** Rainfall per interval as bars, sized to share the time axis with the slider below it. */
export function RainBars({ values, nowIndex, markers = [], height = 38, ariaLabel }: RainBarsProps) {
  const w = 1000;
  const n = values.length;
  const max = Math.max(1, ...values);
  const bw = w / Math.max(1, n);
  return (
    <svg className="chart" viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" role="img" aria-label={ariaLabel} style={{ height }}>
      {values.map((v, i) => {
        const h = (v / max) * (height - 4);
        return (
          <rect key={i} x={i * bw + 0.5} y={height - h} width={Math.max(1, bw - 1)} height={h} fill="var(--rain)" opacity={i < nowIndex ? 0.85 : 0.35} />
        );
      })}
      {markers.map((m) => (
        <line key={m.label} x1={m.index * bw} x2={m.index * bw} y1={0} y2={height} stroke={m.color} strokeWidth={3} />
      ))}
    </svg>
  );
}

export function MiniBar({ value, max, color }: { value: number; max: number; color: string }) {
  const pct = Math.max(0, Math.min(100, (value / Math.max(max, 1e-9)) * 100));
  return (
    <span style={{ display: "inline-block", width: 64, height: 6, borderRadius: 4, background: "var(--surface-3)", overflow: "hidden", verticalAlign: "middle" }}>
      <span style={{ display: "block", width: `${pct}%`, height: "100%", background: color }} />
    </span>
  );
}
