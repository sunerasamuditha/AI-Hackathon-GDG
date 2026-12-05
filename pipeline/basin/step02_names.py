"""Step 2: attach real names to the OSM tank polygons.

Sources, in order of trust:
  1. OpenStreetMap `name` / `name:en` tags on the polygon itself.
  2. GeoNames Sri Lanka gazetteer (CC-BY 4.0; derived from the US NGA GNS gazetteer): hydrographic
     features (reservoirs, lakes, ponds) whose point falls inside or within 400 m of the polygon.
  3. Otherwise the tank is labelled by its nearest populated place ("Tank near Ulagalla"),
     which states a fact instead of inventing a name.

Output: data/tanks_named.geojson
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import httpx
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASIN_BBOX, DATA_DIR, RAW_DIR, USER_AGENT, ensure_dirs, read_json, to_utm, write_json  # noqa: E402

GEONAMES_URL = "https://download.geonames.org/export/dump/LK.zip"
HYDRO_CODES = {"RSV", "RSVI", "RSVT", "LK", "LKI", "LKS", "LKN", "PND", "PNDS", "PNDI", "LGN"}
MATCH_DISTANCE_M = 400.0


def load_geonames() -> list[dict]:
    cache = RAW_DIR / "LK.zip"
    if not cache.is_file():
        resp = httpx.get(GEONAMES_URL, headers={"User-Agent": USER_AGENT}, timeout=120, follow_redirects=True)
        resp.raise_for_status()
        cache.write_bytes(resp.content)
    w, s, e, n = BASIN_BBOX
    margin = 0.03
    rows = []
    with zipfile.ZipFile(io.BytesIO(cache.read_bytes())) as zf:
        text = zf.read("LK.txt").decode("utf-8")
    for line in text.splitlines():
        f = line.split("\t")
        if len(f) < 8:
            continue
        lat, lon = float(f[4]), float(f[5])
        if not (s - margin <= lat <= n + margin and w - margin <= lon <= e + margin):
            continue
        rows.append(
            {
                "geonameid": int(f[0]),
                "name": f[1],
                "ascii": f[2],
                "alt": f[3],
                "lat": lat,
                "lon": lon,
                "fclass": f[6],
                "fcode": f[7],
                "population": int(f[14] or 0),
            }
        )
    return rows


def main() -> None:
    ensure_dirs()
    fc = read_json(DATA_DIR / "osm_tanks.geojson")
    gn = load_geonames()
    hydro = [g for g in gn if g["fclass"] == "H" and g["fcode"] in HYDRO_CODES]
    places = [g for g in gn if g["fclass"] == "P"]
    print(
        f"GeoNames in study area: {len(gn)} features | hydrographic tanks/lakes: {len(hydro)} | "
        f"populated places: {len(places)}"
    )

    hydro_pts = [to_utm(Point(g["lon"], g["lat"])) for g in hydro]
    place_pts = [to_utm(Point(g["lon"], g["lat"])) for g in places]
    hydro_tree, place_tree = STRtree(hydro_pts), STRtree(place_pts)
    used: dict[int, str] = {}
    stats = {"osm": 0, "geonames": 0, "near_place": 0}

    for idx, feat in enumerate(fc["features"]):
        props = feat["properties"]
        poly_utm = to_utm(shape(feat["geometry"]))
        cand = [
            i
            for i in hydro_tree.query(poly_utm.buffer(MATCH_DISTANCE_M))
            if hydro_pts[i].distance(poly_utm) <= MATCH_DISTANCE_M
        ]
        cand.sort(key=lambda i: (hydro_pts[i].distance(poly_utm), hydro_pts[i].distance(poly_utm.centroid)))
        gn_match = next((hydro[i] for i in cand if hydro[i]["geonameid"] not in used), None)
        nearest_place = places[int(place_tree.nearest(poly_utm.centroid))] if places else None
        place_dist = (
            place_pts[places.index(nearest_place)].distance(poly_utm.centroid) if nearest_place else None
        )

        if props.get("osm_name_en") or props.get("osm_name"):
            name, source = props.get("osm_name_en") or props.get("osm_name"), "openstreetmap"
            stats["osm"] += 1
        elif gn_match:
            name, source = gn_match["name"], "geonames"
            used[gn_match["geonameid"]] = name
            stats["geonames"] += 1
        else:
            name, source = (
                (f"Tank near {nearest_place['name']}" if nearest_place else f"Tank {idx + 1}"),
                "nearest_place",
            )
            stats["near_place"] += 1
        props.update(
            {
                "name_en": name,
                "name_source": source,
                "geonames_id": gn_match["geonameid"] if gn_match else None,
                "geonames_name": gn_match["name"] if gn_match else None,
                "nearest_place": nearest_place["name"] if nearest_place else None,
                "nearest_place_km": round(place_dist / 1000.0, 2) if place_dist is not None else None,
            }
        )

    write_json(DATA_DIR / "tanks_named.geojson", fc)
    print("name sources:", stats)
    targets = [
        "badugama",
        "vendaran",
        "bulankulam",
        "meegass",
        "alisthan",
        "alistan",
        "thirappane",
        "tirappane",
        "nachchaduwa",
        "mahakanumulla",
    ]
    for t in targets:
        hits = [g for g in gn if t in g["ascii"].lower() or t in g["alt"].lower()]
        print(
            f"  GeoNames '{t}': "
            + (
                "; ".join(f"{g['name']} [{g['fcode']}] {g['lat']:.4f},{g['lon']:.4f}" for g in hits[:4])
                or "none"
            )
        )
    for f in fc["features"][:12]:
        p = f["properties"]
        print(f"  {p['area_ha']:8.1f} ha  {p['name_en']:<32} ({p['name_source']})")


if __name__ == "__main__":
    main()
