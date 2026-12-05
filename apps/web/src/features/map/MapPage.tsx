import { lazy, Suspense, useEffect, useState } from "react";
import { GitBranch } from "lucide-react";
import { useConfig, useGeometry, useRegistry, useScenario } from "../../lib/api";
import { fmtNumber, tankName } from "../../lib/format";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { RiskCode } from "../../lib/types";
import { SituationPanel } from "../situation/SituationPanel";
import { TankDrawer } from "../tank/TankDrawer";
import { BasinMap, type HoverInfo } from "./BasinMap";
import { TimeBar } from "./TimeBar";
import { useScenarioView } from "./useView";

const StoryMode = lazy(() => import("../story/StoryMode"));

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
  const { scenarioKey, mode, timeIndex, selectedTankId, selectTank, lang, showFlows, toggleFlows, mapType, setMapType, storyStep } = useUi();
  const config = useConfig();
  const registry = useRegistry();
  const geometry = useGeometry();
  const scenario = useScenario(scenarioKey);
  const view = useScenarioView(scenario.data, registry.data, mode, timeIndex);
  const [hover, setHover] = useState<HoverInfo | null>(null);
  const compact = useCompact();

  const error = config.error ?? registry.error ?? geometry.error ?? scenario.error;
  if (error) {
    return (
      <main className="page">
        <div className="page-inner">
          <div className="callout danger">{t("common.error", { message: error.message })}</div>
        </div>
      </main>
    );
  }
  if (!config.data || !registry.data || !geometry.data || !scenario.data || !view) {
    return (
      <main className="page">
        <div className="page-inner muted">{t("common.loading")}</div>
      </main>
    );
  }

  const regime = scenario.data.regime;
  const hoverTank = hover ? registry.data.tanks.find((x) => x.id === hover.id) : undefined;
  const riskWord = (c: RiskCode) => t(`risk.${regime === "maha_cyclone" ? "flood" : "drought"}.${c}` as MessageKey);

  return (
    <main className={`map-page${selectedTankId ? " has-drawer" : ""}`}>
      {config.data.maps_api_key ? (
        <BasinMap
          apiKey={config.data.maps_api_key}
          registry={registry.data}
          geometry={geometry.data}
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
      ) : (
        <div className="map-canvas">
          <div className="map-fallback">{t("map.nokey")}</div>
        </div>
      )}

      <div className="float legend" aria-label={t("legend.title")}>
        {([0, 1, 2, 3] as RiskCode[]).map((c) => (
          <span key={c} className="legend-item">
            <span className="dot" style={{ background: `var(--risk-${c})` }} />
            {riskWord(c)} <span className="muted tabular">{fmtNumber(view.counts[c], lang)}</span>
          </span>
        ))}
      </div>

      <div className="float map-tools">
        <div className="segmented" role="group" aria-label={t("map.type")}>
          {(["hybrid", "terrain", "roadmap"] as const).map((mt) => (
            <button key={mt} type="button" aria-pressed={mapType === mt} onClick={() => setMapType(mt)}>
              {t(`map.type.${mt}` as MessageKey)}
            </button>
          ))}
        </div>
        <button type="button" className="btn btn-sm" aria-pressed={showFlows} onClick={toggleFlows} title={t("map.flows")}>
          <GitBranch size={15} aria-hidden="true" />
          <span className="sr-only">{t("map.flows")}</span>
        </button>
      </div>

      <SituationPanel registry={registry.data} scenario={scenario.data} view={view} />
      {selectedTankId && <TankDrawer registry={registry.data} scenario={scenario.data} view={view} />}
      <TimeBar scenario={scenario.data} />

      {hoverTank && !compact && (
        <div className="map-tooltip" style={{ left: hover!.x + 14, top: hover!.y + 14 }} role="status">
          <strong>{tankName(hoverTank, lang)}</strong>
          <span>
            {riskWord(view.risk[hoverTank.id] ?? 0)} · {fmtNumber(view.fill[hoverTank.id], lang)}%
          </span>
        </div>
      )}
      {storyStep !== null && (
        <Suspense fallback={null}>
          <StoryMode registry={registry.data} scenario={scenario.data} />
        </Suspense>
      )}
    </main>
  );
}
