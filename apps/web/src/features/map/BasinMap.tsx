import { useEffect, useMemo, useRef, useState } from "react";
import { AdvancedMarker, Map as GoogleMap, useMap } from "@vis.gl/react-google-maps";
import { fmtNumber, tankFill, tankName } from "../../lib/format";
import { FlowCanvas } from "./FlowCanvas";
import { useT } from "../../lib/i18n";
import type { FlowCollection, Lang, Regime, Registry, SensorTank, TankStatic } from "../../lib/types";
import type { ScenarioView } from "./useView";

export interface HoverInfo {
  id: string;
  x: number;
  y: number;
}

interface BasinMapProps {
  registry: Registry;
  geometry: GeoJSON.FeatureCollection;
  flows: FlowCollection | undefined;
  sensors: SensorTank[];
  view: ScenarioView;
  regime: Regime;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onHover: (h: HoverInfo | null) => void;
  showFlows: boolean;
  mapType: "hybrid" | "satellite" | "terrain" | "roadmap";
  lang: Lang;
  compact: boolean;
}

/**
 * The 2D satellite map. Must sit inside an <APIProvider> (MapPage provides it for both 2D and 3D).
 *
 * Safety net: if Google Maps ever falls into its error screen (for example when a browser cannot run its
 * WebGL vector map), the map is rebuilt once with raster rendering instead of staying blank.
 */
export function BasinMap(props: BasinMapProps) {
  const [w, s, e, n] = props.registry.study_area.bbox;
  const [raster, setRaster] = useState(false);
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = host.current;
    if (!el || raster) return;
    const watch = new MutationObserver(() => {
      if (el.querySelector(".gm-err-container")) {
        console.warn("Google Maps showed its error screen; rebuilding the map with raster rendering.");
        setRaster(true);
      }
    });
    watch.observe(el, { childList: true, subtree: true });
    return () => watch.disconnect();
  }, [raster]);
  const padding = props.compact
    ? { top: 20, left: 20, right: 20, bottom: Math.round(window.innerHeight * 0.45) }
    : { top: 40, left: 400, right: 40, bottom: 150 };
  return (
    <div ref={host} className="map-host">
      <GoogleMap
        key={raster ? "raster" : "default"}
        className="map-canvas"
        mapId="DEMO_MAP_ID"
        mapTypeId={props.mapType}
        renderingType={raster ? ("RASTER" as google.maps.RenderingType) : undefined}
        defaultBounds={{ north: n, south: s, east: e, west: w, padding }}
        gestureHandling="greedy"
        disableDefaultUI
        clickableIcons={false}
        reuseMaps={!raster}
      />
      <TankLayer {...props} />
      {props.showFlows && props.flows && <FlowCanvas flows={props.flows} spill={props.view.spill} flood={props.regime === "maha_cyclone"} />}
      <Pulses registry={props.registry} view={props.view} regime={props.regime} />
      <SensorBadges registry={props.registry} sensors={props.sensors} onSelect={props.onSelect} />
      <TankLabels registry={props.registry} lang={props.lang} onSelect={props.onSelect} selectedId={props.selectedId} />
      <FocusSelected registry={props.registry} selectedId={props.selectedId} />
    </div>
  );
}

function TankLayer({ geometry, view, regime, selectedId, onSelect, onHover }: BasinMapProps) {
  const map = useMap();
  const state = useRef({ view, regime, selectedId, onSelect, onHover });
  state.current = { view, regime, selectedId, onSelect, onHover };

  useEffect(() => {
    if (!map) return;
    const added = map.data.addGeoJson(geometry, { idPropertyName: "id" });
    const listeners = [
      map.data.addListener("click", (ev: google.maps.Data.MouseEvent) => state.current.onSelect(String(ev.feature.getId()))),
      map.data.addListener("mouseover", (ev: google.maps.Data.MouseEvent) => {
        const dom = ev.domEvent as MouseEvent;
        state.current.onHover({ id: String(ev.feature.getId()), x: dom.clientX ?? 0, y: dom.clientY ?? 0 });
      }),
      map.data.addListener("mouseout", () => state.current.onHover(null)),
    ];
    return () => {
      listeners.forEach((l) => l.remove());
      added.forEach((f) => map.data.remove(f));
    };
  }, [map, geometry]);

  useEffect(() => {
    if (!map) return;
    map.data.setStyle((feature) => {
      const id = String(feature.getId());
      const s = state.current;
      const code = s.view.risk[id] ?? 0;
      const colour = tankFill(code, s.regime);
      const selected = id === s.selectedId;
      return {
        fillColor: colour,
        fillOpacity: selected ? 0.88 : 0.6,
        strokeColor: selected ? "#ffffff" : colour,
        strokeOpacity: 1,
        strokeWeight: selected ? 3 : 1.4,
        zIndex: selected ? 20 : 2 + code,
        cursor: "pointer",
      };
    });
  }, [map, view, regime, selectedId]);

  return null;
}

/** Pulsing rings on tanks at critical level, so danger is visible at a glance. */
function Pulses({ registry, view, regime }: { registry: Registry; view: ScenarioView; regime: Regime }) {
  const hot = useMemo(
    () =>
      registry.tanks
        .filter((t) => (view.risk[t.id] ?? 0) === 3)
        .sort((a, b) => b.area_ha - a.area_ha)
        .slice(0, 60),
    [registry, view],
  );
  const colour = regime === "maha_cyclone" ? "#ff4d4f" : "#c0562f";
  return (
    <>
      {hot.map((t) => (
        <AdvancedMarker key={t.id} position={{ lat: t.lat, lng: t.lon }} zIndex={4} clickable={false}>
          <div className="pulse" style={{ ["--pulse" as string]: colour }}>
            <span />
          </div>
        </AdvancedMarker>
      ))}
    </>
  );
}

function SensorBadges({ registry, sensors, onSelect }: { registry: Registry; sensors: SensorTank[]; onSelect: (id: string) => void }) {
  const t = useT();
  const byId = useMemo(() => new Map(registry.tanks.map((x) => [x.id, x] as const)), [registry]);
  return (
    <>
      {sensors.map((s) => {
        const tank = byId.get(s.tank_id);
        if (!tank) return null;
        return (
          <AdvancedMarker key={s.tank_id} position={{ lat: tank.lat, lng: tank.lon }} zIndex={120} onClick={() => onSelect(tank.id)}>
            <span className="sensor-badge">
              <i />
              {t("sensor.badge")} · {fmtNumber(s.latest.kalman_level_m ?? s.latest.water_level_m, "en", 2)} m
            </span>
          </AdvancedMarker>
        );
      })}
    </>
  );
}

function TankLabels({ registry, lang, onSelect, selectedId }: { registry: Registry; lang: Lang; onSelect: (id: string) => void; selectedId: string | null }) {
  const map = useMap();
  const [viewport, setViewport] = useState<{ zoom: number; bounds: google.maps.LatLngBounds | null }>({ zoom: 11, bounds: null });
  useEffect(() => {
    if (!map) return;
    const update = () => setViewport({ zoom: map.getZoom() ?? 11, bounds: map.getBounds() ?? null });
    const l = map.addListener("idle", update);
    update();
    return () => l.remove();
  }, [map]);
  const labelled = useMemo(() => {
    const { zoom, bounds } = viewport;
    const proj = map?.getProjection();
    const inView = (t: TankStatic) => !bounds || bounds.contains({ lat: t.lat, lng: t.lon });
    const rank = (t: TankStatic) =>
      (t.id === selectedId ? 1e9 : 0) + (t.size_class === "major" ? 1e6 : t.size_class === "medium" ? 1e5 : 0) + (t.name_source !== "nearest_place" ? 1e4 : 0) + t.area_ha;
    const candidates = registry.tanks
      .filter((t) => {
        if (t.id === selectedId) return true;
        if (!inView(t)) return false;
        if (zoom >= 13.5) return true;
        if (zoom >= 12) return t.size_class !== "minor" || t.name_source !== "nearest_place";
        return t.size_class !== "minor";
      })
      .sort((a, b) => rank(b) - rank(a));
    if (!proj) return candidates.slice(0, 40);
    // Greedy de-cluttering in screen space: keep a label only if it does not overlap one already placed.
    const scale = 2 ** zoom;
    const charW = lang === "en" ? 6.6 : 8.6;
    const placed: [number, number, number, number][] = [];
    const out: TankStatic[] = [];
    for (const t of candidates) {
      const pt = proj.fromLatLngToPoint({ lat: t.lat, lng: t.lon });
      if (!pt) continue;
      const x = pt.x * scale;
      const y = pt.y * scale;
      const w = tankName(t, lang).length * charW + 18;
      const box: [number, number, number, number] = [x - w / 2, y - 22, x + w / 2, y];
      const hit = placed.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]);
      if (hit && t.id !== selectedId) continue;
      placed.push(box);
      out.push(t);
      if (out.length >= 60) break;
    }
    return out;
  }, [registry, selectedId, viewport, map, lang]);
  return (
    <>
      {labelled.map((t) => (
        <AdvancedMarker key={t.id} position={{ lat: t.lat, lng: t.lon }} onClick={() => onSelect(t.id)} zIndex={t.id === selectedId ? 100 : 10}>
          <span className={`map-label${t.id === selectedId ? " selected" : ""}${t.size_class === "minor" ? " minor" : ""}`}>{tankName(t, lang)}</span>
        </AdvancedMarker>
      ))}
    </>
  );
}

function FocusSelected({ registry, selectedId }: { registry: Registry; selectedId: string | null }) {
  const map = useMap();
  useEffect(() => {
    if (!map || !selectedId) return;
    const t: TankStatic | undefined = registry.tanks.find((x) => x.id === selectedId);
    if (!t) return;
    const pos = { lat: t.lat, lng: t.lon };
    const bounds = map.getBounds();
    if (!bounds || !bounds.contains(pos) || (map.getZoom() ?? 0) < 12) {
      map.panTo(pos);
      if ((map.getZoom() ?? 0) < 13) map.setZoom(t.size_class === "major" ? 13 : 14);
    }
  }, [map, registry, selectedId]);
  return null;
}
