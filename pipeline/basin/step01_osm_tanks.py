"""Step 1: fetch real tank (wewa) water polygons from OpenStreetMap for the basin.

Output: data/raw/osm_water.json (raw Overpass response) and data/osm_tanks.geojson
(cleaned, merged polygons >= MIN_AREA_HA, with UTM areas). OSM data (c) OpenStreetMap
contributors, ODbL 1.0.

Run: uv run python pipeline/basin/step01_osm_tanks.py
"""

from __future__ import annotations

import sys
from typing import Any

from shapely.geometry import LineString, Polygon, mapping
from shapely.ops import linemerge, polygonize, unary_union

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from common import BASIN_BBOX, DATA_DIR, RAW_DIR, ensure_dirs, overpass, to_utm, write_json  # noqa: E402

MIN_AREA_HA = 1.0
EXCLUDED_WATER = {
    "river",
    "canal",
    "stream",
    "ditch",
    "drain",
    "riverbank",
    "wastewater",
    "pool",
    "basin",
    "fountain",
}


def _query() -> str:
    w, s, e, n = BASIN_BBOX
    bb = f"{s},{w},{n},{e}"
    return f"""
[out:json][timeout:200];
(
  way["natural"="water"]({bb});
  relation["natural"="water"]({bb});
  way["landuse"="reservoir"]({bb});
  relation["landuse"="reservoir"]({bb});
  way["water"="reservoir"]({bb});
);
out geom tags;
"""


def _ring(coords: list[dict[str, float]]) -> list[tuple[float, float]]:
    return [(p["lon"], p["lat"]) for p in coords]


def _element_polygons(el: dict[str, Any]) -> list[Polygon]:
    if el["type"] == "way":
        pts = _ring(el.get("geometry", []))
        if len(pts) >= 4 and pts[0] == pts[-1]:
            return [Polygon(pts)]
        return []
    outers = [
        LineString(_ring(m["geometry"]))
        for m in el.get("members", [])
        if m.get("role") == "outer" and m.get("geometry")
    ]
    inners = [
        LineString(_ring(m["geometry"]))
        for m in el.get("members", [])
        if m.get("role") == "inner" and m.get("geometry")
    ]
    polys = list(polygonize(linemerge(outers))) if outers else []
    holes = list(polygonize(linemerge(inners))) if inners else []
    if holes:
        hole_union = unary_union(holes)
        polys = [p.difference(hole_union) for p in polys]
    return [p for p in polys if not p.is_empty]


def main() -> None:
    ensure_dirs()
    raw = overpass(_query())
    write_json(RAW_DIR / "osm_water.json", raw)
    elements = raw.get("elements", [])
    print(f"Overpass returned {len(elements)} elements")

    candidates: list[dict[str, Any]] = []
    for el in elements:
        tags = el.get("tags", {})
        if (
            tags.get("water") in EXCLUDED_WATER
            or tags.get("intermittent") == "yes"
            and tags.get("water") == "pond"
        ):
            continue
        for poly in _element_polygons(el):
            if not poly.is_valid:
                poly = poly.buffer(0)
            if poly.is_empty:
                continue
            candidates.append({"geom": poly, "osm": f"{el['type']}/{el['id']}", "tags": tags})

    # Merge polygons that touch or overlap (one reservoir mapped as several pieces)
    merged: list[dict[str, Any]] = []
    remaining = sorted(candidates, key=lambda c: -to_utm(c["geom"]).area)
    while remaining:
        base = remaining.pop(0)
        geom, ids, tag_list = base["geom"], [base["osm"]], [base["tags"]]
        changed = True
        while changed:
            changed = False
            for other in list(remaining):
                if geom.intersects(other["geom"]):
                    geom = unary_union([geom, other["geom"]])
                    ids.append(other["osm"])
                    tag_list.append(other["tags"])
                    remaining.remove(other)
                    changed = True
        merged.append({"geom": geom, "osm_ids": ids, "tags": tag_list})

    features = []
    for m in merged:
        geom = m["geom"]
        if geom.geom_type == "MultiPolygon":
            geom = max(geom.geoms, key=lambda g: to_utm(g).area)
        utm = to_utm(geom)
        area_ha = utm.area / 10_000.0
        if area_ha < MIN_AREA_HA:
            continue
        names = [t.get("name") for t in m["tags"] if t.get("name")]
        name_en = next((t.get("name:en") for t in m["tags"] if t.get("name:en")), None)
        rep = geom.representative_point()
        features.append(
            {
                "type": "Feature",
                "geometry": mapping(geom.simplify(0.00003, preserve_topology=True)),
                "properties": {
                    "osm_ids": m["osm_ids"],
                    "osm_name": names[0] if names else None,
                    "osm_name_en": name_en,
                    "water_tag": next((t.get("water") for t in m["tags"] if t.get("water")), None),
                    "area_ha": round(area_ha, 3),
                    "perimeter_m": round(utm.length, 1),
                    "rep_lon": round(rep.x, 6),
                    "rep_lat": round(rep.y, 6),
                },
            }
        )
    features.sort(key=lambda f: -f["properties"]["area_ha"])
    write_json(
        DATA_DIR / "osm_tanks.geojson",
        {
            "type": "FeatureCollection",
            "bbox": list(BASIN_BBOX),
            "attribution": "© OpenStreetMap contributors, ODbL 1.0",
            "features": features,
        },
    )
    areas = [f["properties"]["area_ha"] for f in features]
    print(
        f"{len(features)} tank polygons >= {MIN_AREA_HA} ha | >=5 ha: {sum(a >= 5 for a in areas)} | "
        f">=20 ha: {sum(a >= 20 for a in areas)} | >=100 ha: {sum(a >= 100 for a in areas)} | "
        f"largest: {areas[:5]}"
    )
    print(f"named in OSM: {sum(1 for f in features if f['properties']['osm_name'])}")


if __name__ == "__main__":
    main()
