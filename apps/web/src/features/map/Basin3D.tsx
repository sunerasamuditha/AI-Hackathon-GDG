import { useEffect, useMemo, useRef, useState } from "react";
import { useMapsLibrary } from "@vis.gl/react-google-maps";
import { Orbit, Scan } from "lucide-react";
import { tankFill, tankName } from "../../lib/format";
import { useT } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { FlowCollection, Lang, Regime, Registry } from "../../lib/types";
import type { ScenarioView } from "./useView";

/* Minimal typings for Google Maps Photorealistic 3D (maps3d library) elements used here. */
type Opts = Record<string, unknown>;
type El3D = HTMLElement & Record<string, unknown>;
type Ctor = new (opts?: Opts) => El3D;
interface Map3D extends El3D {
  flyCameraTo(o: Opts): void;
  flyCameraAround(o: Opts): void;
  stopCameraAnimation(): void;
}
interface Maps3DLib {
  Map3DElement: new (opts?: Opts) => Map3D;
  Polygon3DElement: Ctor;
  Polygon3DInteractiveElement?: Ctor;
  Polyline3DElement: Ctor;
  Marker3DElement: Ctor;
  Marker3DInteractiveElement?: Ctor;
}

interface Props {
  registry: Registry;
  geometry: GeoJSON.FeatureCollection;
  flows: FlowCollection | undefined;
  view: ScenarioView;
  regime: Regime;
  selectedId: string | null;
  onSelect: (id: string) => void;
  showFlows: boolean;
  lang: Lang;
}

const ACTIVE_SPILL_M3S = 0.05;

/** Column height in metres above the ground: how full the tank is (exaggerated so it reads from far away). */
const columnHeight = (fillPct: number) => 30 + 3.4 * Math.max(0, Math.min(125, fillPct));

function rgba(hex: string, a: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

/** Largest outer ring of a (multi)polygon, as {lat, lng} points. */
function outerRing(g: GeoJSON.Geometry): { lat: number; lng: number }[] {
  let rings: GeoJSON.Position[][] = [];
  if (g.type === "Polygon") rings = [g.coordinates[0]];
  else if (g.type === "MultiPolygon") rings = g.coordinates.map((p) => p[0]);
  const best = rings.sort((a, b) => b.length - a.length)[0] ?? [];
  return best.map(([lng, lat]) => ({ lat, lng }));
}

type TankRec = { el: El3D; ring: { lat: number; lng: number }[]; key: string };
type LineRec = { el: El3D; on: boolean };

/**
 * One 3D map for the whole session: toggling 2D/3D re-attaches the same element instead of building a new
 * one each time, so the browser never piles up WebGL contexts. Rebuilt only when the data or language changes.
 */
type LabelRec = { tankId: string; marker: { label?: string | null } };
let cache: { key: string; map: Map3D; tanks: Map<string, TankRec>; lines: Map<string, LineRec>; labels: LabelRec[]; lastFly: number } | null =
  null;

function dotTemplate(colour: string): HTMLTemplateElement {
  const tpl = document.createElement("template");
  tpl.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14"><circle cx="7" cy="7" r="5.5" fill="${colour}" stroke="white" stroke-width="2"/></svg>`;
  return tpl;
}

/**
 * The basin on Google's photorealistic 3D map: every tank is a column whose height is how full it is and
 * whose colour is its risk, drainage paths light up where water is spilling, and the camera can fly to a
 * tank or orbit a cascade. Must sit inside an <APIProvider>.
 */
export default function Basin3D({ registry, geometry, flows, view, regime, selectedId, onSelect, showFlows, lang }: Props) {
  const t = useT();
  const lib = useMapsLibrary("maps3d") as unknown as Maps3DLib | null;
  const host = useRef<HTMLDivElement>(null);
  const mapRef = useRef<Map3D | null>(null);
  const tanks = useRef(new Map<string, TankRec>());
  const lines = useRef(new Map<string, LineRec>());
  const labels = useRef<LabelRec[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const flyTo = useUi((s) => s.flyTo);
  const setView3d = useUi((s) => s.setView3d);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  const [w, s, e, n] = registry.study_area.bbox;
  // The camera looks a little west of the basin centre so the basin sits clear of the left-hand panel
  const home = useMemo(() => ({ center: { lat: (s + n) / 2 - 0.06, lng: (w + e) / 2 - 0.045, altitude: 0 }, range: 50000, tilt: 50, heading: 6 }), [w, s, e, n]);

  // Create the 3D map and the tank columns once the library has loaded (or re-attach the session's map).
  useEffect(() => {
    if (!lib || !host.current) return;
    const cacheKey = registry.fingerprint; // labels follow the language in place (effect below)
    if (cache && cache.key === cacheKey) {
      const kept = cache;
      host.current.append(kept.map);
      mapRef.current = kept.map;
      tanks.current = kept.tanks;
      lines.current = kept.lines;
      labels.current = kept.labels;
      setStatus("ready");
      return () => {
        kept.map.remove();
        mapRef.current = null;
      };
    }
    cache?.map.remove();
    cache = null;
    let map: Map3D;
    try {
      map = new lib.Map3DElement({ ...home, mode: "SATELLITE" });
    } catch {
      setStatus("error");
      const id = window.setTimeout(() => setView3d(false), 2500);
      return () => window.clearTimeout(id);
    }
    host.current.append(map);
    mapRef.current = map;
    tanks.current = new Map();
    lines.current = new Map();
    const ready = () => setStatus("ready");
    map.addEventListener("gmp-steadychange", ready, { once: true });
    const fallback = window.setTimeout(ready, 6000);

    const Poly = lib.Polygon3DInteractiveElement ?? lib.Polygon3DElement;
    const made = tanks.current;
    for (const f of geometry.features) {
      const id = String((f.properties as { id?: string } | null)?.id ?? f.id ?? "");
      const ring = outerRing(f.geometry);
      if (!id || ring.length < 3) continue;
      const el = new Poly({ altitudeMode: "RELATIVE_TO_GROUND", extruded: true, strokeColor: "rgba(255,255,255,0.35)", strokeWidth: 0.6, drawsOccludedSegments: false });
      el.addEventListener("gmp-click", () => onSelectRef.current(id));
      map.append(el);
      made.set(id, { el, ring, key: "" });
    }
    const Marker = lib.Marker3DInteractiveElement ?? lib.Marker3DElement;
    labels.current = [];
    for (const tank of registry.tanks) {
      // Label the large tanks with their own names; generated "Tank near …" names would only add clutter
      if (tank.size_class === "minor" || (tank.size_class === "medium" && tank.name_source === "nearest_place")) continue;
      const m = new Marker({ position: { lat: tank.lat, lng: tank.lon, altitude: columnHeight(110) + 60 }, altitudeMode: "RELATIVE_TO_GROUND", label: tankName(tank, lang) });
      m.append(dotTemplate("#0c6b76"));
      m.addEventListener("gmp-click", () => onSelectRef.current(tank.id));
      map.append(m);
      labels.current.push({ tankId: tank.id, marker: m as unknown as LabelRec["marker"] });
    }
    cache = { key: cacheKey, map, tanks: made, lines: lines.current, labels: labels.current, lastFly: 0 };
    return () => {
      window.clearTimeout(fallback);
      map.remove(); // detached, kept in the cache for the next 3D visit
      mapRef.current = null;
    };
    // The map is built once per library load; data props are applied by the effects below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lib]);

  // Tank labels follow the chosen language without rebuilding the 3D scene
  useEffect(() => {
    const byId = new Map(registry.tanks.map((x) => [x.id, x] as const));
    for (const { tankId, marker } of labels.current) {
      const tank = byId.get(tankId);
      if (tank) marker.label = tankName(tank, lang);
    }
  }, [lang, status, registry]);

  // Drainage paths
  useEffect(() => {
    const map = mapRef.current;
    if (!lib || !map || !flows) return;
    const made = lines.current;
    if (showFlows) {
      for (const f of flows.features) {
        if (made.has(f.properties.id)) continue;
        const el = new lib.Polyline3DElement({
          altitudeMode: "CLAMP_TO_GROUND",
          strokeColor: "rgba(189, 238, 255, 0.55)",
          strokeWidth: 2,
        });
        el.path = f.geometry.coordinates.map(([lng, lat]) => ({ lat, lng }));
        map.append(el);
        made.set(f.properties.id, { el, on: false });
      }
    } else {
      made.forEach((l) => l.el.remove());
      made.clear();
    }
  }, [lib, flows, showFlows, status]);

  // Colour, height and flowing paths for the current hour
  useEffect(() => {
    tanks.current.forEach((rec, id) => {
      const fill = view.fill[id] ?? 0;
      const code = view.risk[id] ?? 0;
      const sel = id === selectedId;
      const h = Math.round(columnHeight(fill) / 8) * 8;
      const key = `${h}|${code}|${sel ? 1 : 0}|${regime}`;
      if (key === rec.key) return;
      rec.key = key;
      rec.el.fillColor = rgba(tankFill(code, regime), sel ? 0.95 : 0.8);
      rec.el.strokeColor = sel ? "#ffffff" : "rgba(255,255,255,0.35)";
      rec.el.strokeWidth = sel ? 3 : 0.6;
      rec.el.path = rec.ring.map((p) => ({ ...p, altitude: h }));
    });
    lines.current.forEach((l, id) => {
      const on = regime === "maha_cyclone" && (view.spill[id] ?? 0) > ACTIVE_SPILL_M3S;
      if (on === l.on) return;
      l.on = on;
      l.el.strokeColor = on ? "rgba(76, 201, 240, 0.95)" : "rgba(189, 238, 255, 0.55)";
      l.el.strokeWidth = on ? 5 : 2;
    });
  }, [view, regime, selectedId, status]);

  // Fly to the selected tank
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !selectedId) return;
    const tank = registry.tanks.find((x) => x.id === selectedId);
    if (!tank) return;
    map.flyCameraTo({
      endCamera: { center: { lat: tank.lat - 0.004, lng: tank.lon, altitude: 0 }, range: 1800 + Math.sqrt(tank.area_ha) * 160, tilt: 62, heading: 15 },
      durationMillis: 2200,
    });
  }, [selectedId, registry, status]);

  // Camera requests from the tour
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !flyTo || (cache && cache.lastFly === flyTo.nonce && status === "ready")) return;
    if (cache && status === "ready") cache.lastFly = flyTo.nonce;
    const camera = { center: { lat: flyTo.lat, lng: flyTo.lng, altitude: 0 }, range: flyTo.range, tilt: flyTo.tilt ?? 60, heading: flyTo.heading ?? 10 };
    map.stopCameraAnimation();
    map.flyCameraTo({ endCamera: camera, durationMillis: 2600 });
    if (!flyTo.orbit) return;
    const id = window.setTimeout(() => map.flyCameraAround({ camera, durationMillis: 36000, repeatCount: 1 }), 2700);
    return () => window.clearTimeout(id);
  }, [flyTo, status]);

  const orbit = () => {
    const map = mapRef.current;
    if (!map) return;
    const tank = selectedId ? registry.tanks.find((x) => x.id === selectedId) : undefined;
    const camera = tank
      ? { center: { lat: tank.lat, lng: tank.lon, altitude: 0 }, range: 2600 + Math.sqrt(tank.area_ha) * 180, tilt: 62, heading: 0 }
      : { ...home, tilt: 58 };
    map.stopCameraAnimation();
    map.flyCameraAround({ camera, durationMillis: 30000, repeatCount: 1 });
  };
  const goHome = () => {
    const map = mapRef.current;
    if (!map) return;
    map.stopCameraAnimation();
    map.flyCameraTo({ endCamera: home, durationMillis: 2200 });
  };

  return (
    <div className="map3d">
      <div ref={host} className="map3d-host" />
      {status !== "ready" && <div className="map3d-status">{status === "error" ? t("map.3d.unavailable") : t("map.3d.loading")}</div>}
      <div className="float map3d-bar">
        <button type="button" className="btn btn-sm" onClick={orbit}>
          <Orbit size={15} aria-hidden="true" /> {t("map.3d.orbit")}
        </button>
        <button type="button" className="btn btn-sm" onClick={goHome}>
          <Scan size={15} aria-hidden="true" /> {t("map.3d.basin")}
        </button>
        <span className="xs muted">{t("map.3d.hint")}</span>
      </div>
    </div>
  );
}
