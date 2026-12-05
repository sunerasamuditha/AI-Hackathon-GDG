import { lazy, Suspense, useEffect, useState } from "react";
import { APIProvider } from "@vis.gl/react-google-maps";
import { liveSensors, useConfig, useEdgeReadings, useFlows, useGeometry, useRegistry, useScenario } from "../../lib/api";
import { fmtNumber, tankName } from "../../lib/format";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { RiskCode } from "../../lib/types";
import { SituationPanel } from "../situation/SituationPanel";
import { TankDrawer } from "../tank/TankDrawer";
import { BasinMap, type HoverInfo } from "./BasinMap";
import { MapTools } from "./MapTools";
import { RainOverlay } from "./RainOverlay";
import { LoadError } from "../../components/LoadError";
import { TimeBar } from "./TimeBar";
import { useScenarioView } from "./useView";

const Basin3D = lazy(() => import("./Basin3D"));

function useCompact() {
  const [compact, setCompact] = useState(() => window.matchMedia("(max-width: 900px)").matches);
  useEffect(() => {
    const m = window.matchMedia("(max-width: 900px)");
    const on = () => setCompact(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return compact;
}

export function MapPage() {
  const t = useT();
  const { scenarioKey, mode, timeIndex, selectedTankId, selectTank, lang, showFlows, showRain, mapType, view3d } = useUi();
  const config = useConfig();
  const registry = useRegistry();
  const geometry = useGeometry();
  const flows = useFlows();
  const scenario = useScenario(scenarioKey);
  const edge = useEdgeReadings(true);
  const view = useScenarioView(scenario.data, registry.data, mode, timeIndex);
  const [hover, setHover] = useState<HoverInfo | null>(null);
  const compact = useCompact();
  // Google Maps calls this when it refuses the key (for example a website missing from the key's list)
  const [mapsRefused, setMapsRefused] = useState(false);
  useEffect(() => {
    (window as unknown as { gm_authFailure?: () => void }).gm_authFailure = () => setMapsRefused(true);
  }, []);

  const error = config.error ?? registry.error ?? geometry.error ?? scenario.error;
  if (error) {
    const retry = () => [config, registry, geometry, scenario].forEach((q) => q.error && void q.refetch());
    return <LoadError message={error.message} onRetry={retry} />;
  }
  if (!config.data || !registry.data || !geometry.data || !scenario.data || !view) {
    return (
      <main className="page">
        <div className="page-inner muted">{t("common.loading")}</div>
      </main>
    );
  }

  const regime = scenario.data.regime;
  const flood = regime === "maha_cyclone";
  const hoverTank = hover ? registry.data.tanks.find((x) => x.id === hover.id) : undefined;
  const riskWord = (c: RiskCode) => t(`risk.${flood ? "flood" : "drought"}.${c}` as MessageKey);
  const key = config.data.maps_api_key;
  const sensors = liveSensors(edge.data);
  const rainPerHour = flood ? view.rain / Math.max(1, scenario.data.step_hours) : 0;

  return (
    <main className={`map-page${selectedTankId ? " has-drawer" : ""}${view3d ? " is-3d" : ""}`}>
      {key ? (
        <APIProvider apiKey={key} language={lang} region="LK">
          {view3d ? (
            <Suspense fallback={<div className="map3d" />}>
              <Basin3D
                registry={registry.data}
                geometry={geometry.data}
                flows={flows.data}
                view={view}
                regime={regime}
                selectedId={selectedTankId}
                onSelect={selectTank}
                showFlows={showFlows}
                lang={lang}
              />
            </Suspense>
          ) : (
            <BasinMap
              registry={registry.data}
              geometry={geometry.data}
              flows={flows.data}
              sensors={sensors}
              view={view}
              regime={regime}
              selectedId={selectedTankId}
              onSelect={selectTank}
              onHover={setHover}
              showFlows={showFlows}
              mapType={mapType}
              lang={lang}
              compact={compact}
            />
          )}
        </APIProvider>
      ) : (
        <div className="map-canvas">
          <div className="map-fallback">{t("map.nokey")}</div>
        </div>
      )}
      {showRain && rainPerHour > 0.2 && <RainOverlay mmPerHour={rainPerHour} />}
      {mapsRefused && (
        <div className="float map-refused" role="alert">
          {t("map.refused")}
        </div>
      )}

      <div className="float legend" aria-label={t("legend.title")} data-tour="legend">
        {([0, 1, 2, 3] as RiskCode[]).map((c) => (
          <span key={c} className="legend-item">
            <span className="dot" style={{ background: `var(--risk-${c})` }} />
            {riskWord(c)} <span className="muted tabular">{fmtNumber(view.counts[c], lang)}</span>
          </span>
        ))}
      </div>

      <MapTools can3d={Boolean(key)} />

      <SituationPanel registry={registry.data} scenario={scenario.data} view={view} />
      {selectedTankId && <TankDrawer registry={registry.data} scenario={scenario.data} view={view} sensors={edge.data} />}
      <TimeBar scenario={scenario.data} />

      {hoverTank && !compact && !view3d && (
        <div className="map-tooltip" style={{ left: hover!.x + 14, top: hover!.y + 14 }} role="status">
          <strong>{tankName(hoverTank, lang)}</strong>
          <span>
            {riskWord(view.risk[hoverTank.id] ?? 0)} · {fmtNumber(view.fill[hoverTank.id], lang)}%
          </span>
        </div>
      )}
    </main>
  );
}
