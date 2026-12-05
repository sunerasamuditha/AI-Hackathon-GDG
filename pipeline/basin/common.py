"""Shared helpers for the Ellanga basin data pipeline (real tanks, real satellite data).

Every output written by this pipeline records where each value came from, so the app can show
whether a number is measured, derived or estimated.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import shapely
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(__file__).resolve().parent / "data"
RAW_DIR = DATA_DIR / "raw"

# Anuradhapura basin study area around Thirappane (min_lon, min_lat, max_lon, max_lat).
BASIN_BBOX: tuple[float, float, float, float] = (80.38, 8.08, 80.66, 8.34)
THIRAPPANE_VILLAGE = (8.21572, 80.52298)  # OSM node 2834994101

GCP_PROJECT = os.getenv("EE_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT") or "axiomata-triathlon-26"
USER_AGENT = "ellanga-basin-pipeline/2.0 (research prototype)"

TO_UTM = Transformer.from_crs("EPSG:4326", "EPSG:32644", always_xy=True)
TO_WGS = Transformer.from_crs("EPSG:32644", "EPSG:4326", always_xy=True)

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)


def to_utm(geom: shapely.Geometry) -> shapely.Geometry:
    """Project a WGS84 geometry to UTM zone 44N (metres) for exact areas and distances."""
    return shapely.transform(geom, lambda xy: np.column_stack(TO_UTM.transform(xy[:, 0], xy[:, 1])))


def ensure_dirs() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def overpass(query: str, *, attempts: int = 6, timeout_s: float = 240.0) -> dict[str, Any]:
    """Run an Overpass query with polite retries across public endpoints."""
    last_error = "no attempt"
    for attempt in range(attempts):
        endpoint = OVERPASS_ENDPOINTS[attempt % len(OVERPASS_ENDPOINTS)]
        try:
            resp = httpx.post(
                endpoint, data={"data": query}, headers={"User-Agent": USER_AGENT}, timeout=timeout_s
            )
            if resp.status_code == 200 and resp.text.lstrip().startswith("{"):
                return resp.json()
            last_error = f"{endpoint} -> HTTP {resp.status_code}: {resp.text[:120]!r}"
        except httpx.HTTPError as exc:
            last_error = f"{endpoint} -> {type(exc).__name__}: {exc}"
        time.sleep(min(60.0, 8.0 * (attempt + 1)))
    raise RuntimeError(f"Overpass query failed after {attempts} attempts: {last_error}")
