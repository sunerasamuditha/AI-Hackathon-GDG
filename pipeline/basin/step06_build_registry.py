"""Step 6: build the Ellanga basin tank registry consumed by the API and the web app.

Combines the named OSM polygons (steps 1-2, 4), Earth Engine metrics (step 5, when available) and the
weather grid (step 3). Hydraulic parameters are estimated from each tank's measured area with published
Sri Lankan dry-zone relations; every field records its provenance:

  measured     taken from a dataset (OSM area, DEM elevation, Open Buildings count, satellite water area)
  derived      computed from measured inputs (capacity from area and estimated depth, local catchment)
  estimated    rule-of-thumb from tank size (depth, sluice size, spillway width, command area)
  provisional  temporary stand-in until Earth Engine results exist (topology from 90 m point elevations)

Outputs: data/registry.json (full) and data/tanks_map.geojson (simplified shapes for the map).
"""

from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path
from typing import Any

import httpx
from shapely.geometry import mapping, shape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASIN_BBOX, DATA_DIR, RAW_DIR, USER_AGENT, read_json, to_utm, write_json  # noqa: E402

ELEVATION_API = "https://api.open-meteo.com/v1/elevation"


def size_class(area_ha: float) -> str:
    if area_ha >= 150.0:
        return "major"
    if area_ha >= 40.0:
        return "medium"
    return "minor"


def estimate_params(area_ha: float, catchment_km2: float, klass: str) -> dict[str, Any]:
    """Size-based hydraulic parameters for a Sri Lankan dry-zone tank (all 'estimated' except capacity)."""
    ln_a = math.log(max(area_ha, 0.5))
    if klass == "minor":
        depth = min(4.5, max(1.5, 1.9 + 0.6 * ln_a))
        freeboard, drawdown, command_ratio, notches = 0.9, 0.35, 1.6, 4
        if area_ha < 5:
            sluice_mm, q_max = 150, 0.069
        elif area_ha < 15:
            sluice_mm, q_max = 225, 0.154
        else:
            sluice_mm, q_max = 300, 0.275
        # Ponrajah-style sizing: pass a ~5 m3/s/km2 design flood at ~0.6 m head (Q = 1.7 L h^1.5)
        spill_w = min(150.0, max(8.0, 8.0 + 6.0 * catchment_km2))
    elif klass == "medium":
        depth = min(6.0, max(3.5, 2.5 + 0.55 * ln_a))
        freeboard, drawdown, command_ratio, notches = 1.2, 0.40, 1.8, 6
        sluice_mm, q_max = 600, round(min(2.5, max(0.8, 0.012 * area_ha)), 3)
        spill_w = min(200.0, max(15.0, 12.0 + 2.5 * catchment_km2))
    else:
        depth = min(9.0, max(5.0, 3.0 + 0.6 * ln_a))
        freeboard, drawdown, command_ratio, notches = 1.8, 0.50, 2.0, 8
        sluice_mm, q_max = 1200, round(min(15.0, max(3.0, 0.008 * area_ha)), 3)
        spill_w = min(300.0, max(30.0, 20.0 + 2.0 * catchment_km2))
    capacity = 0.4 * area_ha * 10_000.0 * depth  # Arumugam (1969): V = 0.4 * A_fsl * d_max
    return {
        "fsl_area_ha": round(area_ha, 3),
        "max_depth_m": round(depth, 2),
        "capacity_m3": round(capacity, 1),
        "dead_storage_m3": round(0.12 * capacity, 1),
        "spill_crest_m": round(depth, 2),
        "bund_crest_m": round(depth + freeboard, 2),
        "spill_width_m": round(spill_w, 1),
        "sluice_diameter_mm": sluice_mm,
        "sluice_q_max_m3s": q_max,
        "sluice_notches": notches,
        "command_ha": round(command_ratio * area_ha, 1),
        "return_flow_frac": 0.08,
        "max_safe_drawdown_m_per_day": drawdown,
        "has_gated_spillway": klass != "minor",
        "tier": {"minor": "minor_dad", "medium": "collector_gated", "major": "major_id"}[klass],
        "sar_weed_risk": "high" if area_ha < 5 else ("moderate" if area_ha < 20 else "low"),
    }


def point_elevations(points: list[tuple[float, float]]) -> list[float]:
    cache = RAW_DIR / "elevations.json"
    if cache.is_file():
        cached = read_json(cache)
        if len(cached) == len(points):
            return cached
    out: list[float] = []
    for i in range(0, len(points), 100):
        chunk = points[i : i + 100]
        resp = httpx.get(
            ELEVATION_API,
            params={
                "latitude": ",".join(f"{p[0]:.5f}" for p in chunk),
                "longitude": ",".join(f"{p[1]:.5f}" for p in chunk),
            },
            headers={"User-Agent": USER_AGENT},
            timeout=60,
        )
        resp.raise_for_status()
        out.extend(float(x) for x in resp.json()["elevation"])
    write_json(cache, out)
    return out


MIN_RECEIVER_FRACTION = 0.25
# A minor tank whose MERIT outlet drains more than this sits beside a river, not across it: its 90 m
# outlet cell snapped onto the channel next to it (a village tank's bund would not survive a river's floods).
RIVER_BANK_UPA_KM2 = 50.0
CATCHMENT_NORM = 18.0  # dry-zone minor tank norm: catchment about 18 x the water-spread area


def beside_river(t: dict[str, Any]) -> bool:
    upa = t["ee"].get("upstream_area_km2") or 0.0
    return size_class(t["area_ha"]) == "minor" and upa > RIVER_BANK_UPA_KM2


def can_receive(src: dict[str, Any], dst: dict[str, Any]) -> bool:
    """A tank only takes another tank's spill if it is at least a quarter of its size and not beside a river.

    Village cascades grow downstream; a large reservoir such as Nuwara Wewa spills into a river channel,
    and small tanks are not built across such channels (they would be washed out).
    """
    return not beside_river(dst) and dst["area_ha"] >= MIN_RECEIVER_FRACTION * src["area_ha"]


def measured_topology(tanks: list[dict[str, Any]]) -> dict[str, str | None]:
    """First tank along the MERIT Hydro D8 path that can receive the flow (else the river: terminal)."""
    by_id = {t["id"]: t for t in tanks}
    down: dict[str, str | None] = {}
    for t in tanks:
        hits = t["ee"].get("path_tanks") or (
            [[t["ee"]["downstream_id"], 0]] if t["ee"].get("downstream_id") else []
        )
        down[t["id"]] = next((h for h, _ in hits if h in by_id and can_receive(t, by_id[h])), None)
    return down


def break_cycles(down: dict[str, str | None], area: dict[str, float]) -> list[tuple[str, str]]:
    """Remove the link out of the smallest tank of any cycle (a loop would stop the model's ordering)."""
    removed: list[tuple[str, str]] = []
    for start in list(down):
        path, seen = [], set()
        cur: str | None = start
        while cur is not None and cur not in seen:
            seen.add(cur)
            path.append(cur)
            cur = down.get(cur)
        if cur is not None:  # cur is on a cycle
            loop = path[path.index(cur) :]
            weakest = min(loop, key=lambda k: area[k])
            removed.append((weakest, down[weakest] or ""))
            down[weakest] = None
    return removed


def provisional_topology(tanks: list[dict[str, Any]]) -> dict[str, str | None]:
    """Nearest tank at least 0.5 m lower within 4 km that can receive the flow (stand-in for MERIT Hydro)."""
    down: dict[str, str | None] = {}
    for t in tanks:
        best, best_d = None, 4.0
        for o in tanks:
            if o["id"] == t["id"] or o["elevation_m"] > t["elevation_m"] - 0.5 or not can_receive(t, o):
                continue
            d = math.hypot((o["lat"] - t["lat"]) * 110.6, (o["lon"] - t["lon"]) * 110.0)
            if d < best_d:
                best, best_d = o["id"], d
        down[t["id"]] = best
    return down


def flow_path_to(t: dict[str, Any], dst_id: str | None) -> list[list[float]]:
    """The traced flow path up to the receiving tank, or about 10 km of it when the tank drains to a river."""
    path = t["ee"].get("flow_path", [])
    for h, k in t["ee"].get("path_tanks", []):
        if h == dst_id:
            return path[:k]
    return path[:120]


def nearest_weather_point(lat: float, lon: float, points: list[dict[str, Any]]) -> int:
    return min(
        range(len(points)), key=lambda i: (points[i]["lat"] - lat) ** 2 + (points[i]["lon"] - lon) ** 2
    )


def main() -> None:
    fc = read_json(DATA_DIR / "tanks_named.geojson")
    ee_path = DATA_DIR / "ee_features.json"
    ee_data = read_json(ee_path)["tanks"] if ee_path.is_file() else {}
    weather_pts = read_json(DATA_DIR / "weather_ditwah.json")["points"]
    feats = fc["features"]
    reps = [(f["properties"]["rep_lat"], f["properties"]["rep_lon"]) for f in feats]
    point_elev = point_elevations(reps) if not ee_data else [None] * len(feats)

    tanks: list[dict[str, Any]] = []
    for f, pe in zip(feats, point_elev, strict=True):
        p = f["properties"]
        e = ee_data.get(p["id"], {})
        tanks.append(
            {
                "id": p["id"],
                "osm_ids": p["osm_ids"],
                "name_en": p["name_en"].title() if p["name_en"] == p["name_en"].lower() else p["name_en"],
                "name_si": p.get("name_si"),
                "name_ta": p.get("name_ta"),
                "name_source": p["name_source"],
                "name_local_review": p.get("name_local_review"),
                "nearest_place": p.get("nearest_place"),
                "lat": p["rep_lat"],
                "lon": p["rep_lon"],
                "area_ha": p["area_ha"],
                "perimeter_m": p["perimeter_m"],
                "elevation_m": round(e["elev"], 2) if e.get("elev") is not None else round(pe, 1),
                "ee": e,
            }
        )

    if ee_data:
        downstream = measured_topology(tanks)
        topo_src = (
            "measured:MERIT Hydro D8 flow tracing (Earth Engine); receivers at least 1/4 of source size, "
            "never a minor tank beside a river"
        )
    else:
        downstream = provisional_topology(tanks)
        topo_src = (
            "provisional:nearest lower tank within 4 km and at least 1/4 of source size "
            "(Copernicus 90 m point elevation)"
        )

    by_id = {t["id"]: t for t in tanks}
    for weakest, target in break_cycles(downstream, {t["id"]: t["area_ha"] for t in tanks}):
        print(f"  cycle broken: {weakest} no longer drains into {target}")
    upstream: dict[str, list[str]] = {t["id"]: [] for t in tanks}
    for tid, d in downstream.items():
        if d:
            upstream[d].append(tid)

    # Local catchment: MERIT upstream area at the outlet minus the areas of the tanks whose flow passes
    # through it first (its immediate MERIT upstream tanks), whether or not it receives their spill: a
    # reservoir that bypasses a small tank must not leave its whole drainage area on that tank.
    first_hit = {t["id"]: ((t["ee"].get("path_tanks") or [[None]])[0][0]) for t in tanks}
    passes_through: dict[str, list[str]] = {t["id"]: [] for t in tanks}
    for src, hit in first_hit.items():
        if hit in passes_through:
            passes_through[hit].append(src)

    def norm_catchment(t: dict[str, Any]) -> float:
        return max(0.3, CATCHMENT_NORM * t["area_ha"] / 100.0)

    def drained_by(u: str) -> float:
        """Area accounted for at upstream tank u: its MERIT area, or its own catchment if beside a river."""
        tu = by_id[u]
        return norm_catchment(tu) if beside_river(tu) else (tu["ee"].get("upstream_area_km2") or 0.0)

    for t in tanks:
        upa = t["ee"].get("upstream_area_km2")
        if beside_river(t):
            t["catchment_km2"] = round(norm_catchment(t), 3)
            t["catchment_src"] = (
                f"estimated:{CATCHMENT_NORM:.0f} x water-spread area "
                f"(MERIT outlet is the river beside the tank, {upa:.0f} km2)"
            )
        elif upa is not None:
            local = upa - sum(drained_by(u) for u in passes_through[t["id"]])
            t["catchment_km2"] = round(max(local, 1.5 * t["area_ha"] / 100.0), 3)
            t["catchment_src"] = (
                "derived:MERIT Hydro upstream area minus the tanks whose flow passes through first"
            )
        else:
            t["catchment_km2"] = round(norm_catchment(t), 3)
            t["catchment_src"] = (
                f"estimated:{CATCHMENT_NORM:.0f} x water-spread area (dry-zone minor tank norm)"
            )

    # Total drainage area at each tank (sizes the spillway): its own catchment plus everything routed into it
    total_area: dict[str, float] = {}

    def total_catchment(tid: str, depth: int = 0) -> float:
        if tid in total_area:
            return total_area[tid]
        val = by_id[tid]["catchment_km2"]
        if depth < 300:
            val += sum(total_catchment(u, depth + 1) for u in upstream[tid])
        total_area[tid] = val
        return val

    for t in tanks:
        t["total_catchment_km2"] = round(total_catchment(t["id"]), 3)

    # Cascades = connected components of the drainage forest, named after their terminal tank
    root_of: dict[str, str] = {}
    for t in tanks:
        cur, seen = t["id"], set()
        while downstream.get(cur) and cur not in seen:
            seen.add(cur)
            cur = downstream[cur]
        root_of[t["id"]] = cur
    roots = sorted({r for r in root_of.values()}, key=lambda r: -by_id[r]["area_ha"])
    cascade_id = {r: f"c{idx + 1:03d}" for idx, r in enumerate(roots)}

    out_tanks, map_features = [], []
    for f, t in zip(feats, tanks, strict=True):
        klass = size_class(t["area_ha"])
        params = estimate_params(t["area_ha"], t["total_catchment_km2"], klass)
        buildings = t["ee"].get("buildings_downstream")
        rec = {
            "id": t["id"],
            "osm_ids": t["osm_ids"],
            "name_en": t["name_en"],
            "name_si": t["name_si"],
            "name_ta": t["name_ta"],
            "name_source": t["name_source"],
            "name_local_review": t["name_local_review"],
            "nearest_place": t["nearest_place"],
            "lat": t["lat"],
            "lon": t["lon"],
            "elevation_m": t["elevation_m"],
            "size_class": klass,
            "area_ha": t["area_ha"],
            "perimeter_m": t["perimeter_m"],
            "catchment_km2": t["catchment_km2"],
            "total_catchment_km2": t["total_catchment_km2"],
            "downstream_id": downstream.get(t["id"]),
            "upstream_ids": sorted(upstream[t["id"]]),
            "cascade_id": cascade_id[root_of[t["id"]]],
            "buildings_downstream": buildings,
            "jrc_occurrence_pct": t["ee"].get("occurrence"),
            "land_cover_1km": t["ee"].get("land_cover_1km"),
            "outlet": [t["ee"]["outlet_lon"], t["ee"]["outlet_lat"]] if t["ee"].get("outlet_lon") else None,
            "flow_path": flow_path_to(t, downstream.get(t["id"])),
            "weather_point": nearest_weather_point(t["lat"], t["lon"], weather_pts),
            "params": params,
            "provenance": {
                "geometry": "measured:OpenStreetMap polygon",
                "area_ha": "measured:OpenStreetMap polygon (UTM 44N)",
                "elevation_m": "measured:Copernicus GLO-30 (Earth Engine)"
                if ee_data
                else "measured:Copernicus GLO-90 point (Open-Meteo)",
                "topology": topo_src,
                "catchment_km2": t["catchment_src"],
                "buildings_downstream": "measured:Google Open Buildings v3"
                if buildings is not None
                else "unavailable",
                "capacity_m3": "derived:Arumugam V=0.4*A*d with estimated depth",
                "max_depth_m": "estimated:area-depth relation for dry-zone tanks",
                "sluice": "estimated:size class (Ponrajah 1984 minor-tank standards)",
                "spill_width_m": "estimated:from the drainage area routed into the tank (design flood)",
                "command_ha": "estimated:size-class ratio",
                "names": f"{t['name_source']}; Sinhala/Tamil machine-transliterated (Gemini), pending review",
            },
        }
        out_tanks.append(rec)
        geom = shape(f["geometry"]).simplify(0.00008, preserve_topology=True)
        map_features.append(
            {
                "type": "Feature",
                "geometry": mapping(geom),
                "properties": {
                    "id": t["id"],
                    "name_en": t["name_en"],
                    "size_class": klass,
                    "cascade_id": rec["cascade_id"],
                },
            }
        )

    cascades = []
    used_names: dict[str, int] = {}
    for r in roots:
        members = [t["id"] for t in out_tanks if t["cascade_id"] == cascade_id[r]]
        named = [m for m in members if not by_id[m]["name_en"].startswith("Tank near")]
        anchor = max(named or [r], key=lambda m: by_id[m]["area_ha"])
        base = f"{by_id[anchor]['name_en']} {'cascade' if len(members) > 1 else '(stand-alone tank)'}"
        used_names[base] = used_names.get(base, 0) + 1
        label = (
            base
            if used_names[base] == 1
            else f"{base} {['', 'I', 'II', 'III', 'IV', 'V'][min(used_names[base], 5)]}"
        )
        cascades.append(
            {
                "id": cascade_id[r],
                "name_en": label,
                "terminal_id": r,
                "tank_ids": members,
                "tank_count": len(members),
                "water_area_ha": round(sum(by_id[m]["area_ha"] for m in members), 1),
            }
        )

    w, s, e, n = BASIN_BBOX
    area_km2 = (
        to_utm(shape({"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]})).area
        / 1e6
    )
    registry = {
        "schema_version": "2.0",
        "generated_utc": dt.datetime.now(dt.UTC).isoformat(),
        "study_area": {
            "name": "Anuradhapura basin around Thirappane (Malwathu Oya upper catchment)",
            "bbox": list(BASIN_BBOX),
            "area_km2": round(area_km2, 1),
        },
        "topology_source": topo_src,
        "earth_engine": bool(ee_data),
        "counts": {
            "tanks": len(out_tanks),
            "cascades": len(cascades),
            "multi_tank_cascades": sum(1 for c in cascades if c["tank_count"] > 1),
            "by_class": {
                k: sum(1 for t in out_tanks if t["size_class"] == k) for k in ("major", "medium", "minor")
            },
        },
        "sources": [
            "© OpenStreetMap contributors (ODbL)",
            "GeoNames (CC-BY 4.0)",
            "Copernicus DEM",
            "Copernicus ERA5 via Open-Meteo (CC-BY 4.0)",
            "Google Earth Engine datasets (see ee_features.json)",
        ],
        "tanks": out_tanks,
        "cascades": cascades,
    }
    write_json(DATA_DIR / "registry.json", registry)
    write_json(
        DATA_DIR / "tanks_map.geojson",
        {
            "type": "FeatureCollection",
            "attribution": "© OpenStreetMap contributors",
            "features": map_features,
        },
    )
    c = registry["counts"]
    print(
        f"registry: {c['tanks']} tanks | {c['cascades']} cascades "
        f"({c['multi_tank_cascades']} with >1 tank) | {c['by_class']}"
    )
    print(f"topology: {topo_src}")
    for cas in cascades[:8]:
        print(
            f"  {cas['id']} {cas['name_en']:<40} {cas['tank_count']:3d} tanks  {cas['water_area_ha']:8.1f} ha"
        )


if __name__ == "__main__":
    main()
