import { useEffect } from "react";
import { Pause, Play } from "lucide-react";
import { RainBars } from "../../components/charts";
import { fmtDateTime } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { ScenarioPayload } from "../../lib/types";

export function TimeBar({ scenario }: { scenario: ScenarioPayload }) {
  const t = useT();
  const { lang, timeIndex, setTimeIndex, playing, setPlaying } = useUi();
  const max = scenario.time.length - 1;
  const step = scenario.step_hours;

  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      const s = useUi.getState();
      if (s.timeIndex >= max) {
        s.setPlaying(false);
        return;
      }
      s.setTimeIndex(s.timeIndex + 1);
    }, scenario.regime === "maha_cyclone" ? 240 : 320);
    return () => window.clearInterval(id);
  }, [playing, max, scenario.regime]);

  const m = scenario.metrics;
  const markers: { index: number; label: string; color: string }[] = [];
  if (typeof m.trigger_h === "number") markers.push({ index: m.trigger_h / step, label: t("time.decision"), color: "var(--brand)" });
  if (typeof m.heavy_rain_start_h === "number") markers.push({ index: m.heavy_rain_start_h / step, label: t("time.heavy"), color: "var(--risk-3)" });
  const when = fmtDateTime(scenario.time[timeIndex] ?? scenario.time[0], lang);
  const live = scenario.key === "live";
  const rainLabel = live ? t("time.forecast", { hours: step }) : t("time.rain", { hours: step });

  return (
    <div className="float timebar" role="group" aria-label={t("time.step")}>
      <div className="timebar-controls">
        <button
          type="button"
          className="btn btn-icon btn-primary"
          aria-label={playing ? t("time.pause") : t("time.play")}
          onClick={() => {
            if (!playing && timeIndex >= max) setTimeIndex(0);
            setPlaying(!playing);
          }}
        >
          {playing ? <Pause size={17} /> : <Play size={17} />}
        </button>
        <div>
          <div className="timebar-time" aria-live="polite">
            {live && timeIndex === 0 && <span className="now-pill">{t("time.now")}</span>}
            {when}
          </div>
          <div className="xs muted">{rainLabel}</div>
        </div>
      </div>
      <div className="timebar-track">
        <RainBars values={scenario.basin_rain_mm} nowIndex={timeIndex} markers={markers} ariaLabel={rainLabel} />
        <input
          type="range"
          min={0}
          max={max}
          value={timeIndex}
          aria-label={t("time.step")}
          aria-valuetext={when}
          onChange={(e) => {
            setPlaying(false);
            setTimeIndex(Number(e.target.value));
          }}
        />
        {markers.length > 0 && (
          <div className="xs muted" style={{ display: "flex", gap: 14, marginTop: 2 }}>
            {markers.map((mk) => (
              <span key={mk.label} style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                <span style={{ width: 10, height: 3, background: mk.color, display: "inline-block", borderRadius: 2 }} />
                {mk.label}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
