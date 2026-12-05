"""Fresh Sentinel-1 radar passes from Google Earth Engine while the server runs (for Live mode).

Every 12 hours the server asks Earth Engine for Sentinel-1 passes over the basin from the last 30 days that
the dataset does not have yet, and measures each tank's water area exactly as the data pipeline does (VV
backscatter below -15.5 dB after a 3x3 focal median, inside the OpenStreetMap outline plus 60 m, scenes
covering at least 80 % of the tank). New passes are added to the satellite data in memory, so Live mode always
starts from the latest radar look. Without Earth Engine access the dataset's latest pass is used.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path
from typing import Any

from ellanga_hydrology.basin import RADAR_KEYS, BasinRegistry

log = logging.getLogger("ellanga.radar")

S1_WATER_VV_DB = -15.5
LIVE_KEY = "s1_live"
_initialised: set[str] = set()


def _ee(project: str) -> Any:
    import ee

    if project not in _initialised:
        ee.Initialize(project=project)  # credentials: Cloud Run service account, or local gcloud login
        _initialised.add(project)
    return ee


def known_pass_days(registry: BasinRegistry) -> set[str]:
    sat = registry.satellite or {}
    return {o["time"][:10] for k in RADAR_KEYS for obs in sat.get(k, {}).values() for o in obs}


def fetch_new_passes(
    registry: BasinRegistry, project: str, days: int = 30
) -> dict[str, list[dict[str, Any]]]:
    """Water area per tank for Sentinel-1 passes of the last `days` days that the data does not have yet."""
    ee = _ee(project)
    w, s, e, n = registry.raw["study_area"]["bbox"]
    region = ee.Geometry.Rectangle([w, s, e, n])
    today = dt.datetime.now(dt.UTC).date()
    col = (
        ee.ImageCollection("COPERNICUS/S1_GRD")
        .filterBounds(region)
        .filterDate((today - dt.timedelta(days=days)).isoformat(), (today + dt.timedelta(days=1)).isoformat())
        .filter(ee.Filter.eq("instrumentMode", "IW"))
        .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
    )
    ids = col.aggregate_array("system:index").getInfo()
    times = col.aggregate_array("system:time_start").getInfo()
    sats = col.aggregate_array("platform_number").getInfo()
    known = known_pass_days(registry)
    passes: list[tuple[str, str, str]] = []
    for idx, t_ms, sat in sorted(zip(ids, times, sats, strict=True), key=lambda x: x[1]):
        when = dt.datetime.fromtimestamp(t_ms / 1000, dt.UTC).strftime("%Y-%m-%dT%H:%MZ")
        if when[:10] in known or any(p[1][:10] == when[:10] for p in passes):
            continue
        passes.append((idx, when, sat))
    if not passes:
        return {}

    outlines = json.loads((Path(registry.data_dir) / "tanks_named.geojson").read_text(encoding="utf-8"))
    tanks = ee.FeatureCollection(
        [
            ee.Feature(ee.Geometry(f["geometry"]).buffer(60, 5), {"id": f["properties"]["id"]})
            for f in outlines["features"]
        ]
    )
    area = ee.Image.pixelArea().divide(10_000)
    out: dict[str, list[dict[str, Any]]] = {}
    for idx, when, sat in passes:
        img = ee.Image(f"COPERNICUS/S1_GRD/{idx}").select("VV").focalMedian(1.5, "square", "pixels")
        stats = (
            img.lt(S1_WATER_VV_DB)
            .unmask(0)
            .multiply(area)
            .rename("water_ha")
            .addBands(img.mask().unmask(0).multiply(area).rename("valid_ha"))
            .addBands(area.rename("total_ha"))
            .reduceRegions(collection=tanks, reducer=ee.Reducer.sum(), scale=10, tileScale=8)
            .getInfo()
        )
        for f in stats["features"]:
            p = f["properties"]
            total = p.get("total_ha") or 0
            if total and (p.get("valid_ha") or 0) / total > 0.8:
                out.setdefault(p["id"], []).append(
                    {
                        "time": when,
                        "satellite": f"Sentinel-1{sat}",
                        "scene": idx,
                        "water_ha": round(p.get("water_ha") or 0, 2),
                    }
                )
        log.info("Earth Engine: new Sentinel-1 pass %s measured for %d tanks", when, len(stats["features"]))
    return out


def merge_passes(registry: BasinRegistry, new: dict[str, list[dict[str, Any]]]) -> int:
    """Add new passes to the in-memory satellite data (key 's1_live'); returns how many tank observations."""
    if not new:
        return 0
    if registry.satellite is None:
        registry.satellite = {}
    live = registry.satellite.setdefault(LIVE_KEY, {})
    count = 0
    for tid, obs in new.items():
        have = {o["time"] for o in live.get(tid, [])}
        fresh = [o for o in obs if o["time"] not in have]
        live[tid] = sorted([*live.get(tid, []), *fresh], key=lambda o: o["time"])
        count += len(fresh)
    return count
