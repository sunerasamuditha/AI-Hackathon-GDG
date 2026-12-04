#!/usr/bin/env python3
"""Build a hydro-conditioned 64x64 3D Terrain DEM Grid for Thirappane Cascade.

Fetches real Copernicus DEM (GLO-90 / GLO-30) elevations over Thirappane, Anuradhapura
(8.200-8.255 deg N, 80.500-80.555 deg E) via batched calls to the free Open-Meteo
Elevation API (`https://api.open-meteo.com/v1/elevation`), projects exact bounds into
UTM Zone 44N (`EPSG:32644`) and centered local ENU meters for Three.js WebGPU->WebGL2,
and hydro-conditions all 6 IWMI tank basins + earthen bund crests + cascade drainage
channels so rising 3D water obeys real topography.

Writes: pipeline/geo/data/thirappane_dem_grid.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from thirappane_geometry import (  # noqa: E402
    CASCADE_BBOX_WGS84,
    TANKS_BY_ID,
    THIRAPPANE_TANKS,
    build_tank_polygon_utm_and_wgs84,
    latlon_to_utm44n,
    point_in_polygon,
    tank_anchor_points_wgs84,
)

OPEN_METEO_ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"
DATA_DIR = _THIS_DIR / "data"
GRID_ROWS = 64
GRID_COLS = 64
DEFAULT_SAMPLE_GRID = 24  # 24x24 = 576 real Copernicus DEM points (6 batches of 96; stays under burst limits)
BATCH_SIZE = 96


def build_grid_axes(
    rows: int = GRID_ROWS,
    cols: int = GRID_COLS,
) -> tuple[list[float], list[float]]:
    """Return (lats_north_to_south, lons_west_to_east) covering CASCADE_BBOX_WGS84."""
    min_lon, min_lat, max_lon, max_lat = CASCADE_BBOX_WGS84
    lats = [round(max_lat - r * (max_lat - min_lat) / (rows - 1), 6) for r in range(rows)]
    lons = [round(min_lon + c * (max_lon - min_lon) / (cols - 1), 6) for c in range(cols)]
    return lats, lons


def upsample_grid_bilinear(
    coarse: list[list[float]],
    target_rows: int = GRID_ROWS,
    target_cols: int = GRID_COLS,
) -> list[list[float]]:
    """Deterministically bilinearly upsample a real Copernicus DEM matrix to target_rows x target_cols."""
    src_r = len(coarse)
    src_c = len(coarse[0])
    if src_r == target_rows and src_c == target_cols:
        return [[float(v) for v in row] for row in coarse]

    out: list[list[float]] = []
    for r in range(target_rows):
        gy = r * (src_r - 1) / (target_rows - 1)
        r0 = int(math.floor(gy))
        r1 = min(src_r - 1, r0 + 1)
        ty = gy - r0
        row_vals: list[float] = []
        for c in range(target_cols):
            gx = c * (src_c - 1) / (target_cols - 1)
            c0 = int(math.floor(gx))
            c1 = min(src_c - 1, c0 + 1)
            tx = gx - c0
            v00 = coarse[r0][c0]
            v01 = coarse[r0][c1]
            v10 = coarse[r1][c0]
            v11 = coarse[r1][c1]
            top = v00 * (1.0 - tx) + v01 * tx
            bot = v10 * (1.0 - tx) + v11 * tx
            row_vals.append(round(top * (1.0 - ty) + bot * ty, 2))
        out.append(row_vals)
    return out


def fetch_copernicus_dem_grid(
    sample_rows: int = DEFAULT_SAMPLE_GRID,
    sample_cols: int = DEFAULT_SAMPLE_GRID,
    batch_size: int = BATCH_SIZE,
    timeout_s: float = 20.0,
    pace_s: float = 1.2,
) -> tuple[list[list[float]], dict[str, Any]]:
    """Fetch real Copernicus DEM elevations via batched Open-Meteo Elevation API calls."""
    s_lats, s_lons = build_grid_axes(sample_rows, sample_cols)
    coords: list[tuple[float, float]] = [(la, lo) for la in s_lats for lo in s_lons]
    flat_elev: list[float] = []
    num_batches = math.ceil(len(coords) / batch_size)

    for b_idx in range(num_batches):
        chunk = coords[b_idx * batch_size : (b_idx + 1) * batch_size]
        lat_param = ",".join(f"{la:.5f}" for la, _ in chunk)
        lon_param = ",".join(f"{lo:.5f}" for _, lo in chunk)
        url = f"{OPEN_METEO_ELEVATION_URL}?latitude={lat_param}&longitude={lon_param}"

        last_err: Exception | None = None
        for attempt in range(5):
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "EllangaDEMBuilder/1.0"},
                )
                with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                vals = payload.get("elevation")
                if not isinstance(vals, list) or len(vals) != len(chunk):
                    raise RuntimeError(f"Unexpected elevation response length in batch {b_idx}")
                flat_elev.extend(float(v) for v in vals)
                last_err = None
                break
            except urllib.error.HTTPError as exc:
                last_err = exc
                if exc.code == 429:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    if retry_after and retry_after.isdigit():
                        wait_s = float(retry_after)
                    else:
                        wait_s = 5.0 * (attempt + 1)
                    time.sleep(min(30.0, wait_s))
                else:
                    time.sleep(1.0 * (attempt + 1))
            except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
                last_err = exc
                time.sleep(1.0 * (attempt + 1))
        if last_err is not None:
            msg = f"Failed Open-Meteo Elevation batch {b_idx}/{num_batches}: {last_err}"
            raise RuntimeError(msg) from last_err
        if b_idx + 1 < num_batches:
            time.sleep(pace_s)

    coarse_matrix = [flat_elev[r * sample_cols : (r + 1) * sample_cols] for r in range(sample_rows)]
    upsampled = upsample_grid_bilinear(coarse_matrix, GRID_ROWS, GRID_COLS)
    provenance = {
        "provider": "Open-Meteo Elevation API (Copernicus DEM GLO-90 / GLO-30)",
        "endpoint": OPEN_METEO_ELEVATION_URL,
        "sampled_grid_shape": [sample_rows, sample_cols],
        "points_fetched": len(flat_elev),
        "api_batches": num_batches,
        "batch_size": batch_size,
        "upsampling_method": (
            "native_64x64"
            if (sample_rows == GRID_ROWS and sample_cols == GRID_COLS)
            else f"bilinear_{sample_rows}x{sample_cols}_to_{GRID_ROWS}x{GRID_COLS}"
        ),
        "is_real_copernicus_dem": True,
        "fetched_at_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    return upsampled, provenance


def _nearest_grid_cell(lat: float, lon: float, lats: list[float], lons: list[float]) -> tuple[int, int]:
    r = min(range(len(lats)), key=lambda i: abs(lats[i] - lat))
    c = min(range(len(lons)), key=lambda j: abs(lons[j] - lon))
    return r, c


def _bresenham_cells(r0: int, c0: int, r1: int, c1: int) -> list[list[int]]:
    """Deterministic grid path between two cells (row, col)."""
    cells: list[list[int]] = []
    dr = abs(r1 - r0)
    dc = abs(c1 - c0)
    sr = 1 if r0 < r1 else -1
    sc = 1 if c0 < c1 else -1
    err = dr - dc
    r, c = r0, c0
    while True:
        cells.append([r, c])
        if r == r1 and c == c1:
            break
        e2 = 2 * err
        if e2 > -dc:
            err -= dc
            r += sr
        if e2 < dr:
            err += dr
            c += sc
    return cells


def hydro_condition_dem(
    raw_grid: list[list[float]],
    lats: list[float],
    lons: list[float],
) -> tuple[list[list[float]], dict[str, list[list[int]]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Carve exact IWMI tank bathymetry, earthen bund crests, and monotonic drainage channels."""
    rows = len(lats)
    cols = len(lons)
    grid = [[float(v) for v in row] for row in raw_grid]

    # Precompute UTM44N coordinates for every grid cell
    cell_utm: list[list[tuple[float, float]]] = [
        [latlon_to_utm44n(lats[r], lons[c]) for c in range(cols)] for r in range(rows)
    ]

    basin_masks: dict[str, list[list[int]]] = {}
    tank_elevations: dict[str, dict[str, Any]] = {}

    prev_spill_asl: float | None = None
    for tank in THIRAPPANE_TANKS:
        utm_ring, _, exact_area_ha, _ = build_tank_polygon_utm_and_wgs84(tank)
        cx, cy = latlon_to_utm44n(tank.lat, tank.lon)
        az = math.radians(tank.bund_azimuth_deg)
        ux, uy = math.sin(az), math.cos(az)  # Downstream bund unit vector

        # Collect all grid cells whose centers fall inside the exact tank polygon
        mask_cells: list[list[int]] = []
        for r in range(rows):
            for c in range(cols):
                ex, ny = cell_utm[r][c]
                if point_in_polygon(ex, ny, utm_ring):
                    mask_cells.append([r, c])

        # Guarantee tiny headwater tanks (e.g. 2.5 ha Badugama) have at least a crisp 2x2 footprint
        center_r, center_c = _nearest_grid_cell(tank.lat, tank.lon, lats, lons)
        if len(mask_cells) < 4:
            for dr in (0, 1):
                for dc in (0, 1):
                    rr = min(rows - 1, max(0, center_r + dr))
                    cc = min(cols - 1, max(0, center_c + dc))
                    if [rr, cc] not in mask_cells:
                        mask_cells.append([rr, cc])

        # Anchor spill crest ASL to real local Copernicus DEM median while guaranteeing
        # strictly monotonic SE->NW hydraulic cascade head drop (>= 2.5 m per tank step).
        local_raw = sorted(raw_grid[r][c] for r, c in mask_cells)
        local_median = local_raw[len(local_raw) // 2]
        if prev_spill_asl is None:
            spill_asl = round(max(118.0, local_median), 2)
        else:
            # Stay close to real Copernicus DEM while enforcing >= 2.5 m cascade drop
            target_drop = 3.2 if tank.tier == "minor_dad" else 3.8
            target_spill = max(100.5, min(local_median + 1.5, prev_spill_asl - target_drop))
            spill_asl = round(min(prev_spill_asl - 2.5, target_spill), 2)
        prev_spill_asl = spill_asl

        bed_floor_asl = round(spill_asl - tank.max_depth_m, 2)
        freeboard_design_m = round(tank.bund_crest_m - tank.spill_crest_m, 2)
        bund_crest_asl = round(spill_asl + freeboard_design_m, 2)

        # Compute normalized distance inside basin so deepest point is near downstream bund (sorowwa)
        radius_m = max(85.0, math.sqrt(tank.fsl_area_ha * 10_000.0 / math.pi))
        for r, c in mask_cells:
            ex, ny = cell_utm[r][c]
            dx_m, dy_m = ex - cx, ny - cy
            # Downstream projection along bund axis: deeper near bund (+u), shallower at thaulla (-u)
            proj_u = (dx_m * ux + dy_m * uy) / radius_m
            radial = math.hypot(dx_m, dy_m) / (radius_m * 1.15)
            bowl_factor = max(0.22, 1.0 - 0.58 * (radial**1.6))
            bund_deepening = 0.85 + 0.15 * max(-1.0, min(1.0, proj_u))
            depth_here = tank.max_depth_m * min(1.0, bowl_factor * bund_deepening)
            grid[r][c] = round(spill_asl - depth_here, 2)

        # Raise crisp earthen bund crest (wew bemma) immediately downstream of basin cells
        mask_set = {(r, c) for r, c in mask_cells}
        bund_cells: list[list[int]] = []
        for r, c in mask_cells:
            # NW downstream neighbor is (r - 1, c) or (r, c - 1)
            for nr, nc in ((r - 1, c), (r, c - 1), (r - 1, c - 1)):
                if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in mask_set:
                    ex, ny = cell_utm[nr][nc]
                    if ((ex - cx) * ux + (ny - cy) * uy) > 0.25 * radius_m:
                        grid[nr][nc] = round(max(grid[nr][nc], bund_crest_asl), 2)
                        if [nr, nc] not in bund_cells:
                            bund_cells.append([nr, nc])

        basin_masks[tank.id] = mask_cells
        tank_elevations[tank.id] = {
            "tank_id": tank.id,
            "name_en": tank.name_en,
            "center_row_col": [center_r, center_c],
            "basin_cell_count": len(mask_cells),
            "bund_cell_count": len(bund_cells),
            "raw_copernicus_median_m_asl": round(local_median, 2),
            "bed_floor_m_asl": bed_floor_asl,
            "spill_crest_m_asl": spill_asl,
            "bund_crest_m_asl": bund_crest_asl,
            "max_depth_m": tank.max_depth_m,
            "fsl_area_ha": round(exact_area_ha, 2),
            "capacity_m3": tank.capacity_m3,
        }

    # Trace and monotonically condition cascade drainage paths between consecutive tanks
    drainage_paths: list[dict[str, Any]] = []
    all_basin_cells = {tuple(rc) for cells in basin_masks.values() for rc in cells}
    for tank in THIRAPPANE_TANKS:
        if tank.downstream_id is None:
            continue
        ds = TANKS_BY_ID[tank.downstream_id]
        up_bund_lat, up_bund_lon = tank_anchor_points_wgs84(tank)["bund_crest"]
        ds_thaulla_lat, ds_thaulla_lon = tank_anchor_points_wgs84(ds)["thaulla"]
        r0, c0 = _nearest_grid_cell(up_bund_lat, up_bund_lon, lats, lons)
        r1, c1 = _nearest_grid_cell(ds_thaulla_lat, ds_thaulla_lon, lats, lons)
        path_cells = _bresenham_cells(r0, c0, r1, c1)

        up_spill = tank_elevations[tank.id]["spill_crest_m_asl"]
        ds_spill = tank_elevations[ds.id]["spill_crest_m_asl"]
        n_steps = max(1, len(path_cells) - 1)
        for step_idx, (rr, cc) in enumerate(path_cells):
            if (rr, cc) in all_basin_cells:
                continue
            frac = step_idx / n_steps
            channel_target = round(up_spill - 0.35 - frac * max(0.5, (up_spill - ds_spill) - 0.15), 2)
            grid[rr][cc] = round(min(grid[rr][cc], channel_target), 2)

        drainage_paths.append(
            {
                "from_tank_id": tank.id,
                "to_tank_id": ds.id,
                "start_row_col": [r0, c0],
                "end_row_col": [r1, c1],
                "head_drop_m": round(up_spill - ds_spill, 2),
                "cells": path_cells,
            }
        )

    # Round final matrix to 2 decimals for compact fast-loading JSON
    grid_rounded = [[round(v, 2) for v in row] for row in grid]
    return grid_rounded, basin_masks, tank_elevations, drainage_paths


def build_dem_payload(sample_grid: int = DEFAULT_SAMPLE_GRID) -> dict[str, Any]:
    """Fetch real Copernicus DEM, hydro-condition Thirappane basins, and assemble JSON payload."""
    lats, lons = build_grid_axes(GRID_ROWS, GRID_COLS)
    raw_grid, dem_prov = fetch_copernicus_dem_grid(sample_grid, sample_grid)
    conditioned_grid, basin_masks, tank_elevations, drainage_paths = hydro_condition_dem(
        raw_grid, lats, lons
    )

    min_lon, min_lat, max_lon, max_lat = CASCADE_BBOX_WGS84
    sw_e, sw_n = latlon_to_utm44n(min_lat, min_lon)
    ne_e, ne_n = latlon_to_utm44n(max_lat, max_lon)
    origin_lat = (min_lat + max_lat) / 2.0
    origin_lon = (min_lon + max_lon) / 2.0
    origin_e, origin_n = latlon_to_utm44n(origin_lat, origin_lon)

    width_m = round(ne_e - sw_e, 2)
    height_m = round(ne_n - sw_n, 2)

    raw_flat = [v for row in raw_grid for v in row]
    cond_flat = [v for row in conditioned_grid for v in row]

    return {
        "schema_version": "1.0.0",
        "name": "thirappane_cascade_dem_64x64",
        "grid": {
            "rows": GRID_ROWS,
            "cols": GRID_COLS,
            "row_order": "north_to_south",
            "col_order": "west_to_east",
            "vertical_units": "meters_above_sea_level",
            "cell_size_x_m": round(width_m / (GRID_COLS - 1), 2),
            "cell_size_y_m": round(height_m / (GRID_ROWS - 1), 2),
        },
        "bounds": {
            "wgs84_bbox": {
                "min_lon": min_lon,
                "min_lat": min_lat,
                "max_lon": max_lon,
                "max_lat": max_lat,
            },
            "epsg_32644_utm44n": {
                "crs": "EPSG:32644",
                "min_easting_m": round(sw_e, 2),
                "max_easting_m": round(ne_e, 2),
                "min_northing_m": round(sw_n, 2),
                "max_northing_m": round(ne_n, 2),
                "width_m": width_m,
                "height_m": height_m,
            },
            "local_enu_m": {
                "origin_wgs84": {"lat": round(origin_lat, 6), "lon": round(origin_lon, 6)},
                "origin_epsg_32644": {"easting_m": round(origin_e, 2), "northing_m": round(origin_n, 2)},
                "x_min_m": round(sw_e - origin_e, 2),
                "x_max_m": round(ne_e - origin_e, 2),
                "z_min_m": round(-(ne_n - origin_n), 2),
                "z_max_m": round(-(sw_n - origin_n), 2),
                "threejs_convention": "+X East, +Y Elevation (ASL), -Z North",
            },
        },
        "provenance": {
            **dem_prov,
            "hydro_conditioning": (
                "Raw Copernicus DEM GLO-90/30 grid combined with IWMI RR-48 tank bathymetry "
                "carving, earthen bund (wew bemma) crest reinforcement, and monotonic "
                "upstream-to-downstream cascade drainage channel conditioning."
            ),
            "raw_copernicus_stats_m_asl": {
                "min": round(min(raw_flat), 2),
                "max": round(max(raw_flat), 2),
                "mean": round(sum(raw_flat) / len(raw_flat), 2),
            },
            "conditioned_stats_m_asl": {
                "min": round(min(cond_flat), 2),
                "max": round(max(cond_flat), 2),
                "mean": round(sum(cond_flat) / len(cond_flat), 2),
            },
        },
        "tank_elevations": tank_elevations,
        "basin_masks": basin_masks,
        "drainage_paths": drainage_paths,
        "elevation_m_asl": conditioned_grid,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DATA_DIR)
    parser.add_argument(
        "--sample-grid",
        type=int,
        default=DEFAULT_SAMPLE_GRID,
        help=(
            "Real Copernicus DEM sample grid size N "
            "(NxN fetched via Open-Meteo, bilinearly upsampled to 64x64)."
        ),
    )
    args = parser.parse_args(argv)

    try:
        payload = build_dem_payload(sample_grid=args.sample_grid)
    except RuntimeError as exc:
        print(f"ERROR building DEM: {exc}", file=sys.stderr)
        return 1

    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.out_dir / "thirappane_dem_grid.json"
    # Compact row formatting keeps the 64x64 grid fast-loading and easy to inspect
    out_path.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")

    prov = payload["provenance"]
    size_kb = out_path.stat().st_size / 1024.0
    print(
        f"[OK] {out_path.name} ({size_kb:.1f} KB) | "
        f"{prov['points_fetched']} real Copernicus DEM pts ({prov['api_batches']} batches) | "
        f"raw={prov['raw_copernicus_stats_m_asl']} | "
        f"conditioned={prov['conditioned_stats_m_asl']}"
    )
    for tid, info in payload["tank_elevations"].items():
        print(
            f"     - {tid:14s}: bed={info['bed_floor_m_asl']:6.2f}m "
            f"spill={info['spill_crest_m_asl']:6.2f}m "
            f"bund={info['bund_crest_m_asl']:6.2f}m "
            f"(cells={info['basin_cell_count']:2d}, raw_med={info['raw_copernicus_median_m_asl']:6.2f}m)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
