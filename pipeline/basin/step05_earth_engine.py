"""Step 5: Google Earth Engine analysis for every tank (requires an EE-registered Cloud project).

For each OSM tank polygon this computes, with Earth Engine:
  - water-surface elevation (Copernicus GLO-30 DEM, median inside the polygon)
  - cascade topology: outlet pixel (max upstream area) and the next tank downstream, found by tracing
    MERIT Hydro D8 flow directions (~90 m), plus upstream drainage area -> local catchment area
  - buildings in the downstream flow corridor (Google Open Buildings v3, confidence >= 0.75)
  - 40-year water occurrence (JRC Global Surface Water 1984-2021)
  - land cover in a 1 km ring (Dynamic World, 2026 dry-season mode)
  - measured water area time series: Sentinel-2 monthly (Cloud Score+ masked MNDWI) and every
    Sentinel-1 radar pass (VV backscatter threshold) in the Cyclone Ditwah and Yala 2026 windows, plus a
    pre-Ditwah history (Oct 2024 - Oct 2025) so replays size each tank's full extent from earlier passes only

Flow paths are traced on a MERIT grid PAD_DEG wider than the study area, so tanks on its edge (Nuwara Wewa
sits on the northern one) keep their downstream path and buildings corridor.

Outputs: data/ee_features.json, data/satellite.json
Run (after EE registration): uv run python pipeline/basin/step05_earth_engine.py [--only topology|history]
  --only topology   recompute topology and static metrics only (ee_features.json; satellite.json untouched)
  --only history    add the pre-Ditwah Sentinel-1 history to satellite.json only
"""

from __future__ import annotations

import datetime as dt
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import ee
import numpy as np
import shapely
from shapely.geometry import LineString, mapping, shape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BASIN_BBOX, DATA_DIR, GCP_PROJECT, read_json, write_json  # noqa: E402

MERIT_SCALE_DEG = 1.0 / 1200.0  # 3 arc-seconds
D8 = {
    1: (0, 1),
    2: (1, 1),
    4: (1, 0),
    8: (1, -1),
    16: (0, -1),
    32: (-1, -1),
    64: (-1, 0),
    128: (-1, 1),
}  # (drow, dcol)
PAD_DEG = 0.06  # ~6.6 km margin around the study area for flow tracing (paths, corridors)
HISTORY_WINDOW = ("2024-10-01", "2025-11-01")  # Sentinel-1 passes before the Ditwah replay
CORRIDOR_KM = 3.0
CORRIDOR_HALF_WIDTH_M = 250.0
S1_WATER_VV_DB = -15.5
S2_MNDWI_WATER = 0.0
CS_CLEAR = 0.60
WORKERS = 6  # concurrent Earth Engine requests (well under the per-project limit)


def _get(obj: Any, what: str, attempts: int = 4) -> Any:
    """getInfo() with a fixed back-off for transient Earth Engine errors (busy, timeouts)."""
    for k in range(attempts):
        try:
            return obj.getInfo()
        except ee.EEException as exc:
            if k == attempts - 1:
                raise
            print(f"  retry {what}: {str(exc)[:120]}")
            time.sleep(5 * (k + 1))
    return None


def _fc(features: list[dict[str, Any]], buffer_m: float = 0.0) -> ee.FeatureCollection:
    out = []
    for f in features:
        g = ee.Geometry(f["geometry"])
        if buffer_m:
            g = g.buffer(buffer_m, 5)
        out.append(ee.Feature(g, {"id": f["properties"]["id"]}))
    return ee.FeatureCollection(out)


def _by_id(fc_info: dict[str, Any], keys: list[str]) -> dict[str, dict[str, Any]]:
    return {f["properties"]["id"]: {k: f["properties"].get(k) for k in keys} for f in fc_info["features"]}


def merit_arrays() -> tuple[np.ndarray, np.ndarray, float, float, int, int]:
    """Download MERIT Hydro flow direction and upstream area for the basin plus a PAD_DEG margin."""
    w, s, e, n = BASIN_BBOX
    w, s, e, n = w - PAD_DEG, s - PAD_DEG, e + PAD_DEG, n + PAD_DEG
    width = int(math.ceil((e - w) / MERIT_SCALE_DEG))
    height = int(math.ceil((n - s) / MERIT_SCALE_DEG))
    img = ee.Image("MERIT/Hydro/v1_0_1").select(["dir", "upa"])
    arr = ee.data.computePixels(
        {
            "expression": img,
            "fileFormat": "NUMPY_NDARRAY",
            "grid": {
                "dimensions": {"width": width, "height": height},
                "affineTransform": {
                    "scaleX": MERIT_SCALE_DEG,
                    "shearX": 0,
                    "translateX": w,
                    "shearY": 0,
                    "scaleY": -MERIT_SCALE_DEG,
                    "translateY": n,
                },
                "crsCode": "EPSG:4326",
            },
        }
    )
    dirs = np.asarray(arr["dir"]).astype(np.int16) & 0xFF  # MERIT int8 storage: 128 arrives as -128
    return dirs.astype(np.int32), np.asarray(arr["upa"]).astype(np.float64), w, n, width, height


def topology(features: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    dirs, upa, w, n, width, height = merit_arrays()
    polys = [shape(f["geometry"]) for f in features]
    ids = [f["properties"]["id"] for f in features]
    owner = np.full((height, width), -1, dtype=np.int32)
    col_lon = w + (np.arange(width) + 0.5) * MERIT_SCALE_DEG
    row_lat = n - (np.arange(height) + 0.5) * MERIT_SCALE_DEG
    # Largest tanks first so a small tank inside a big one's buffer keeps its own pixels
    for i in sorted(range(len(polys)), key=lambda k: -polys[k].area):
        bp = polys[i].buffer(0.0004)  # ~44 m: lets 90 m cells register small tanks
        minx, miny, maxx, maxy = bp.bounds
        cols = np.where((col_lon >= minx) & (col_lon <= maxx))[0]
        rows = np.where((row_lat >= miny) & (row_lat <= maxy))[0]
        if len(cols) == 0 or len(rows) == 0:
            continue
        xx, yy = np.meshgrid(col_lon[cols], row_lat[rows])
        inside = shapely.contains_xy(bp, xx, yy)
        rr, cc = np.nonzero(inside)
        owner[rows[rr], cols[cc]] = i
    out: dict[str, dict[str, Any]] = {}
    for i, tid in enumerate(ids):
        cells = np.argwhere(owner == i)
        if len(cells) == 0:  # tiny tank: use the cell under its representative point
            rp = polys[i].representative_point()
            r = min(height - 1, max(0, int((n - rp.y) / MERIT_SCALE_DEG)))
            c = min(width - 1, max(0, int((rp.x - w) / MERIT_SCALE_DEG)))
            cells = np.array([[r, c]])
        r0, c0 = max(cells, key=lambda rc: upa[rc[0], rc[1]])
        # Follow the D8 path past the first tank too: step06 skips receivers far smaller than the source
        # (a reservoir's spill runs down the river, not through a village tank on its bank).
        r, c, path, hits = int(r0), int(c0), [], []
        for _ in range(4000):
            d = int(dirs[r, c])
            if d not in D8:
                break
            dr, dc = D8[d]
            r, c = r + dr, c + dc
            if not (0 <= r < height and 0 <= c < width):
                break
            path.append((w + (c + 0.5) * MERIT_SCALE_DEG, n - (r + 0.5) * MERIT_SCALE_DEG))
            o = int(owner[r, c])
            if o >= 0 and o != i and all(ids[o] != h[0] for h in hits):
                hits.append((ids[o], len(path)))
                if len(hits) >= 8:
                    break
        out[tid] = {
            "outlet_lon": round(w + (c0 + 0.5) * MERIT_SCALE_DEG, 6),
            "outlet_lat": round(n - (r0 + 0.5) * MERIT_SCALE_DEG, 6),
            "upstream_area_km2": round(float(upa[r0, c0]), 3),
            "downstream_id": hits[0][0] if hits else None,
            "path_tanks": [[h, k] for h, k in hits],
            "flow_path": [[round(x, 6), round(y, 6)] for x, y in path[:1200]],
        }
    return out


def corridors(features: list[dict[str, Any]], topo: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    km_per_deg = 111.0
    out = []
    for f in features:
        t = topo[f["properties"]["id"]]
        pts = [(t["outlet_lon"], t["outlet_lat"])] + [tuple(p) for p in t["flow_path"]]
        line, acc = [pts[0]], 0.0
        for a, b in zip(pts, pts[1:], strict=False):
            acc += math.hypot(b[0] - a[0], b[1] - a[1]) * km_per_deg
            line.append(b)
            if acc >= CORRIDOR_KM:
                break
        if len(line) < 2:
            line.append((line[0][0] + 0.0003, line[0][1]))
        out.append({"id": f["properties"]["id"], "geometry": mapping(LineString(line))})
    return out


def static_metrics(
    features: list[dict[str, Any]], topo: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    tanks = _fc(features)
    dem = ee.ImageCollection("COPERNICUS/DEM/GLO30_2024_1").select("DEM").mosaic().rename("elev")
    jrc = ee.Image("JRC/GSW1_4/GlobalSurfaceWater").select(["occurrence", "max_extent"])
    stats = _get(
        dem.addBands(jrc).reduceRegions(collection=tanks, reducer=ee.Reducer.median(), scale=30, tileScale=4),
        "DEM/JRC",
    )
    out = _by_id(stats, ["elev", "occurrence", "max_extent"])

    # Downstream exposure: Open Buildings inside a 250 m corridor along the first 3 km of flow path
    cor = ee.FeatureCollection(
        [
            ee.Feature(ee.Geometry(c["geometry"]).buffer(CORRIDOR_HALF_WIDTH_M, 10), {"id": c["id"]})
            for c in corridors(features, topo)
        ]
    )
    w, s, e, n = BASIN_BBOX
    bld = (
        ee.FeatureCollection("GOOGLE/Research/open-buildings/v3/polygons")
        .filterBounds(ee.Geometry.Rectangle([w - 0.05, s - 0.05, e + 0.05, n + 0.05]))
        .filter(ee.Filter.gte("confidence", 0.75))
    )
    counted = _get(cor.map(lambda z: z.set("buildings", bld.filterBounds(z.geometry()).size())), "buildings")
    for k, v in _by_id(counted, ["buildings"]).items():
        out[k]["buildings_downstream"] = v["buildings"]

    # Land cover in a 1 km ring (Dynamic World mode, Jan-Sep 2026)
    ring = ee.FeatureCollection(
        [
            ee.Feature(
                ee.Geometry(f["geometry"]).buffer(1000, 20).difference(ee.Geometry(f["geometry"]), 20),
                {"id": f["properties"]["id"]},
            )
            for f in features
        ]
    )
    dw = (
        ee.ImageCollection("GOOGLE/DYNAMICWORLD/V1")
        .filterBounds(ee.Geometry.Rectangle([w, s, e, n]))
        .filterDate("2026-01-01", "2026-10-01")
        .select("label")
        .mode()
    )
    lc = _get(
        dw.reduceRegions(collection=ring, reducer=ee.Reducer.frequencyHistogram(), scale=10, tileScale=8),
        "Dynamic World",
    )
    classes = [
        "water",
        "trees",
        "grass",
        "flooded_vegetation",
        "crops",
        "shrub_and_scrub",
        "built",
        "bare",
        "snow_and_ice",
    ]
    for f in lc["features"]:
        hist = f["properties"].get("histogram") or {}
        total = sum(hist.values()) or 1
        out[f["properties"]["id"]]["land_cover_1km"] = {
            classes[int(k)]: round(100 * v / total, 1) for k, v in hist.items() if int(k) < len(classes)
        }
    return out


def s2_monthly(features: list[dict[str, Any]], start: str, end: str) -> dict[str, list[dict[str, Any]]]:
    w, s, e, n = BASIN_BBOX
    region = ee.Geometry.Rectangle([w, s, e, n])
    tanks = _fc(features, buffer_m=60)
    s2 = ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED").filterBounds(region).filterDate(start, end)
    cs = ee.ImageCollection("GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED")
    s2 = s2.linkCollection(cs, ["cs_cdf"])

    def prep(img: ee.Image) -> ee.Image:
        clear = img.select("cs_cdf").gte(CS_CLEAR)
        mndwi = img.normalizedDifference(["B3", "B11"]).rename("mndwi")
        return mndwi.updateMask(clear).addBands(clear.rename("clear"))

    months: list[str] = []
    d = dt.date.fromisoformat(start)
    stop = dt.date.fromisoformat(end)
    while d < stop:
        months.append(d.isoformat()[:7])
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    series: dict[str, list[dict[str, Any]]] = {f["properties"]["id"]: [] for f in features}
    area = ee.Image.pixelArea().divide(10_000)

    def one_month(m: str) -> tuple[str, list[dict[str, Any]], int]:
        m0 = dt.date.fromisoformat(m + "-01")
        m1 = (m0.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        col = s2.filterDate(m0.isoformat(), m1.isoformat()).map(prep)
        n_scenes = int(_get(col.size(), f"S2 {m} size"))
        if n_scenes == 0:
            return m, [], 0
        comp = col.select("mndwi").median()
        water = comp.gt(S2_MNDWI_WATER).unmask(0).multiply(area).rename("water_ha")
        valid = comp.mask().unmask(0).multiply(area).rename("valid_ha")
        total = area.rename("total_ha")
        res = _get(
            water.addBands(valid)
            .addBands(total)
            .reduceRegions(collection=tanks, reducer=ee.Reducer.sum(), scale=10, tileScale=8),
            f"S2 {m}",
        )
        return m, res["features"], n_scenes

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for m, feats_out, n_scenes in pool.map(one_month, months):
            for f in feats_out:
                p = f["properties"]
                tot = p.get("total_ha") or 0
                series[p["id"]].append(
                    {
                        "month": m,
                        "water_ha": round(p.get("water_ha") or 0, 2),
                        "valid_frac": round((p.get("valid_ha") or 0) / tot, 3) if tot else 0,
                    }
                )
            print(f"  S2 {m}: {n_scenes} scenes")
    return series


def s1_passes(features: list[dict[str, Any]], start: str, end: str) -> dict[str, list[dict[str, Any]]]:
    w, s, e, n = BASIN_BBOX
    region = ee.Geometry.Rectangle([w, s, e, n])
    tanks = _fc(features, buffer_m=60)
    col = (
        ee.ImageCollection("COPERNICUS/S1_GRD")
        .filterBounds(region)
        .filterDate(start, end)
        .filter(ee.Filter.eq("instrumentMode", "IW"))
        .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
    )
    info = _get(col.aggregate_array("system:index"), "S1 ids")
    times = _get(col.aggregate_array("system:time_start"), "S1 times")
    sats = _get(col.aggregate_array("platform_number"), "S1 platforms")
    area = ee.Image.pixelArea().divide(10_000)
    series: dict[str, list[dict[str, Any]]] = {f["properties"]["id"]: [] for f in features}
    passes: list[tuple[str, str, str]] = []
    seen_days: set[str] = set()
    for idx, t_ms, sat in sorted(zip(info, times, sats, strict=True), key=lambda x: x[1]):
        day = dt.datetime.fromtimestamp(t_ms / 1000, dt.UTC).strftime("%Y-%m-%dT%H:%MZ")
        if day[:10] in seen_days:
            continue
        seen_days.add(day[:10])
        passes.append((idx, day, sat))

    def one_pass(item: tuple[str, str, str]) -> tuple[str, str, str, list[dict[str, Any]]]:
        idx, day, sat = item
        img = ee.Image(f"COPERNICUS/S1_GRD/{idx}").select("VV").focalMedian(1.5, "square", "pixels")
        water = img.lt(S1_WATER_VV_DB).unmask(0).multiply(area).rename("water_ha")
        valid = img.mask().unmask(0).multiply(area).rename("valid_ha")
        total = area.rename("total_ha")
        res = _get(
            water.addBands(valid)
            .addBands(total)
            .reduceRegions(collection=tanks, reducer=ee.Reducer.sum(), scale=10, tileScale=8),
            f"S1 {day}",
        )
        return idx, day, sat, res["features"]

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for idx, day, sat, feats_out in pool.map(one_pass, passes):
            for f in feats_out:
                p = f["properties"]
                tot = p.get("total_ha") or 0
                vf = (p.get("valid_ha") or 0) / tot if tot else 0
                if vf > 0.8:
                    series[p["id"]].append(
                        {
                            "time": day,
                            "satellite": f"Sentinel-1{sat}",
                            "scene": idx,
                            "water_ha": round(p.get("water_ha") or 0, 2),
                        }
                    )
            print(f"  S1 {day} Sentinel-1{sat}")
    return series


def _static_payload(feats: list[dict[str, Any]], t0: float) -> dict[str, Any]:
    topo = topology(feats)
    print(f"topology: {sum(1 for t in topo.values() if t['downstream_id'])} tanks drain into another tank")
    print(f"flow paths: {sum(1 for t in topo.values() if not t['flow_path'])} tanks without one")
    metrics = static_metrics(feats, topo)
    print(f"static metrics done (elevation, JRC, Open Buildings, Dynamic World) at {time.time() - t0:.0f} s")
    return {
        "generated_utc": dt.datetime.now(dt.UTC).isoformat(),
        "datasets": {
            "dem": "COPERNICUS/DEM/GLO30_2024_1",
            "hydro": "MERIT/Hydro/v1_0_1",
            "buildings": "GOOGLE/Research/open-buildings/v3/polygons",
            "jrc": "JRC/GSW1_4/GlobalSurfaceWater",
            "landcover": "GOOGLE/DYNAMICWORLD/V1",
        },
        "merit_window_pad_deg": PAD_DEG,
        "tanks": {tid: {**topo[tid], **metrics.get(tid, {})} for tid in topo},
    }


def main() -> None:
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    ee.Initialize(project=GCP_PROJECT)
    t0 = time.time()
    today = dt.date.today().isoformat()
    recent_start = (dt.date.today() - dt.timedelta(days=60)).isoformat()
    fc = read_json(DATA_DIR / "tanks_named.geojson")
    feats = fc["features"]
    print(f"Earth Engine analysis for {len(feats)} tanks" + (f" (only {only})" if only else ""))
    if only in (None, "topology"):
        write_json(DATA_DIR / "ee_features.json", _static_payload(feats, t0))
        if only == "topology":
            return
    if only == "history":
        sat = read_json(DATA_DIR / "satellite.json")
        sat["s1_history"] = s1_passes(feats, *HISTORY_WINDOW)
        sat["history_window"] = list(HISTORY_WINDOW)
        write_json(DATA_DIR / "satellite.json", sat)
        print(f"Sentinel-1 history written ({time.time() - t0:.0f} s)")
        return
    sat = {
        "generated_utc": dt.datetime.now(dt.UTC).isoformat(),
        "method": {
            "s2": (
                f"COPERNICUS/S2_SR_HARMONIZED monthly median MNDWI > {S2_MNDWI_WATER}, "
                f"Cloud Score+ cs_cdf >= {CS_CLEAR}, 60 m buffer"
            ),
            "s1": (
                f"COPERNICUS/S1_GRD IW VV < {S1_WATER_VV_DB} dB after 3x3 focal median, "
                "60 m buffer, scenes with >80% coverage"
            ),
        },
        "s2_monthly": s2_monthly(feats, "2024-01-01", (dt.date.today().replace(day=1)).isoformat()),
        "s1_history": s1_passes(feats, *HISTORY_WINDOW),
        "history_window": list(HISTORY_WINDOW),
        "s1_ditwah": s1_passes(feats, "2025-11-01", "2026-01-16"),
        "s1_yala": s1_passes(feats, "2026-07-01", "2026-10-16"),
        "s1_recent": s1_passes(feats, recent_start, today),
        "recent_window": [recent_start, today],
    }
    write_json(DATA_DIR / "satellite.json", sat)
    print(f"satellite series written ({time.time() - t0:.0f} s in total)")


if __name__ == "__main__":
    main()
