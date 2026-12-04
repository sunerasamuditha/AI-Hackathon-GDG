"""Canonical Thirappane 6-tank cascade geometry & WGS84 <-> UTM Zone 44N (EPSG:32644) math.

Grounded in IWMI Research Report 48 (Jayatilaka et al., 2001/2003) and Arumugam (1969)
tank capacity geometry (V = 0.4 * A_fsl * d_max). Shared across the GEE/STAC SAR
virtual sensor and the 64x64 Three.js DEM hydro-conditioning builder.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

# Cascade bounding box covering all 6 tanks in Thirappane DS, Anuradhapura District
CASCADE_BBOX_WGS84: tuple[float, float, float, float] = (80.500, 8.200, 80.555, 8.255)
# (min_lon, min_lat, max_lon, max_lat)

# WGS84 ellipsoid constants for exact UTM Zone 44N (EPSG:32644, central meridian 81 deg E)
_WGS84_A = 6378137.0
_WGS84_F = 1.0 / 298.257223563
_WGS84_E2 = 2.0 * _WGS84_F - _WGS84_F * _WGS84_F
_WGS84_EP2 = _WGS84_E2 / (1.0 - _WGS84_E2)
_UTM_K0 = 0.9996
_UTM44_LON0_RAD = math.radians(81.0)
_UTM_FALSE_EASTING = 500_000.0

TankIdLiteral = Literal[
    "badugama",
    "vendarankulama",
    "bulankulama",
    "meegassegama",
    "alisthana",
    "thirappane",
]


@dataclass(frozen=True)
class TankGeoSpec:
    id: TankIdLiteral
    name_en: str
    name_si: str
    name_ta: str
    tier: Literal["minor_dad", "collector_gated"]
    upstream_ids: tuple[TankIdLiteral, ...]
    downstream_id: TankIdLiteral | None
    lat: float
    lon: float
    fsl_area_ha: float
    max_depth_m: float
    capacity_m3: float
    dead_storage_m3: float
    spill_crest_m: float
    bund_crest_m: float
    return_flow_frac: float
    sar_weed_risk: Literal["low", "moderate", "high"]
    bund_azimuth_deg: float = 315.0  # Downstream bund faces NW toward Malwathu Oya
    aspect_ratio: float = 1.35  # Length-to-width ratio along valley axis


# Ordered strictly upstream -> downstream along the Thirappane SE->NW drainage valley.
# Meegassegama parameters match packages/contracts/tests/test_contracts.py exactly.
THIRAPPANE_TANKS: tuple[TankGeoSpec, ...] = (
    TankGeoSpec(
        id="badugama",
        name_en="Badugama Wewa",
        name_si="බදුගම වැව",
        name_ta="பதுகம குளம்",
        tier="minor_dad",
        upstream_ids=(),
        downstream_id="vendarankulama",
        lat=8.2045,
        lon=80.5455,
        fsl_area_ha=2.5,
        max_depth_m=2.10,
        capacity_m3=21_000.0,
        dead_storage_m3=2_100.0,
        spill_crest_m=2.10,
        bund_crest_m=2.90,
        return_flow_frac=0.06,
        sar_weed_risk="high",
        bund_azimuth_deg=312.0,
        aspect_ratio=1.25,
    ),
    TankGeoSpec(
        id="vendarankulama",
        name_en="Vendarankulama Wewa",
        name_si="වෙන්දරන්කුලම වැව",
        name_ta="வெந்தரன்குளம்",
        tier="minor_dad",
        upstream_ids=("badugama",),
        downstream_id="bulankulama",
        lat=8.2105,
        lon=80.5385,
        fsl_area_ha=11.4,
        max_depth_m=2.85,
        capacity_m3=129_960.0,
        dead_storage_m3=12_996.0,
        spill_crest_m=2.85,
        bund_crest_m=3.75,
        return_flow_frac=0.08,
        sar_weed_risk="high",
        bund_azimuth_deg=315.0,
        aspect_ratio=1.35,
    ),
    TankGeoSpec(
        id="bulankulama",
        name_en="Bulankulama Wewa",
        name_si="බුලන්කුලම වැව",
        name_ta="புலன்குளம்",
        tier="minor_dad",
        upstream_ids=("vendarankulama",),
        downstream_id="meegassegama",
        lat=8.2160,
        lon=80.5320,
        fsl_area_ha=16.7,
        max_depth_m=3.54,
        capacity_m3=236_472.0,
        dead_storage_m3=23_647.2,
        spill_crest_m=3.54,
        bund_crest_m=4.44,
        return_flow_frac=0.10,
        sar_weed_risk="moderate",
        bund_azimuth_deg=316.0,
        aspect_ratio=1.40,
    ),
    TankGeoSpec(
        id="meegassegama",
        name_en="Meegassegama Wewa",
        name_si="මීගස්සේගම වැව",
        name_ta="மீகஸ்ஸேகம குளம்",
        tier="minor_dad",
        upstream_ids=("bulankulama",),
        downstream_id="alisthana",
        lat=8.2210,
        lon=80.5260,
        fsl_area_ha=29.0,
        max_depth_m=3.64,
        capacity_m3=422_240.0,
        dead_storage_m3=42_224.0,
        spill_crest_m=3.64,
        bund_crest_m=4.64,
        return_flow_frac=0.125,
        sar_weed_risk="low",
        bund_azimuth_deg=318.0,
        aspect_ratio=1.42,
    ),
    TankGeoSpec(
        id="alisthana",
        name_en="Alisthana Wewa",
        name_si="අලිස්තාන වැව",
        name_ta="அலிஸ்தான குளம்",
        tier="minor_dad",
        upstream_ids=("meegassegama",),
        downstream_id="thirappane",
        lat=8.2315,
        lon=80.5185,
        fsl_area_ha=14.5,
        max_depth_m=3.10,
        capacity_m3=179_800.0,
        dead_storage_m3=17_980.0,
        spill_crest_m=3.10,
        bund_crest_m=4.00,
        return_flow_frac=0.05,
        sar_weed_risk="moderate",
        bund_azimuth_deg=320.0,
        aspect_ratio=1.32,
    ),
    TankGeoSpec(
        id="thirappane",
        name_en="Thirappane Wewa",
        name_si="තිරප්පනේ වැව",
        name_ta="திரப்பனே குளம்",
        tier="collector_gated",
        upstream_ids=("alisthana",),
        downstream_id=None,
        lat=8.2430,
        lon=80.5095,
        fsl_area_ha=68.0,
        max_depth_m=4.50,
        capacity_m3=1_224_000.0,
        dead_storage_m3=122_400.0,
        spill_crest_m=4.50,
        bund_crest_m=5.80,
        return_flow_frac=0.04,
        sar_weed_risk="low",
        bund_azimuth_deg=310.0,
        aspect_ratio=1.48,
    ),
)

TANKS_BY_ID: dict[TankIdLiteral, TankGeoSpec] = {t.id: t for t in THIRAPPANE_TANKS}


def latlon_to_utm44n(lat_deg: float, lon_deg: float) -> tuple[float, float]:
    """Convert WGS84 (lat, lon) in degrees to EPSG:32644 (Easting, Northing) in meters."""
    phi = math.radians(lat_deg)
    lam = math.radians(lon_deg)
    sin_phi = math.sin(phi)
    cos_phi = math.cos(phi)
    tan_phi = math.tan(phi)

    n = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_phi * sin_phi)
    t = tan_phi * tan_phi
    c = _WGS84_EP2 * cos_phi * cos_phi
    a_term = cos_phi * (lam - _UTM44_LON0_RAD)

    e2 = _WGS84_E2
    e4 = e2 * e2
    e6 = e4 * e2
    m = _WGS84_A * (
        (1.0 - e2 / 4.0 - 3.0 * e4 / 64.0 - 5.0 * e6 / 256.0) * phi
        - (3.0 * e2 / 8.0 + 3.0 * e4 / 32.0 + 45.0 * e6 / 1024.0) * math.sin(2.0 * phi)
        + (15.0 * e4 / 256.0 + 45.0 * e6 / 1024.0) * math.sin(4.0 * phi)
        - (35.0 * e6 / 3072.0) * math.sin(6.0 * phi)
    )

    easting = _UTM_FALSE_EASTING + _UTM_K0 * n * (
        a_term
        + (1.0 - t + c) * (a_term**3) / 6.0
        + (5.0 - 18.0 * t + t * t + 72.0 * c - 58.0 * _WGS84_EP2) * (a_term**5) / 120.0
    )
    northing = _UTM_K0 * (
        m
        + n
        * tan_phi
        * (
            (a_term**2) / 2.0
            + (5.0 - t + 9.0 * c + 4.0 * c * c) * (a_term**4) / 24.0
            + (61.0 - 58.0 * t + t * t + 600.0 * c - 330.0 * _WGS84_EP2) * (a_term**6) / 720.0
        )
    )
    return easting, northing


def utm44n_to_latlon(easting: float, northing: float) -> tuple[float, float]:
    """Convert EPSG:32644 (Easting, Northing) in meters back to WGS84 (lat, lon) in degrees."""
    e2 = _WGS84_E2
    e4 = e2 * e2
    e6 = e4 * e2
    e1 = (1.0 - math.sqrt(1.0 - e2)) / (1.0 + math.sqrt(1.0 - e2))

    x = easting - _UTM_FALSE_EASTING
    m = northing / _UTM_K0
    mu = m / (_WGS84_A * (1.0 - e2 / 4.0 - 3.0 * e4 / 64.0 - 5.0 * e6 / 256.0))

    phi1 = (
        mu
        + (3.0 * e1 / 2.0 - 27.0 * (e1**3) / 32.0) * math.sin(2.0 * mu)
        + (21.0 * e1 * e1 / 16.0 - 55.0 * (e1**4) / 32.0) * math.sin(4.0 * mu)
        + (151.0 * (e1**3) / 96.0) * math.sin(6.0 * mu)
        + (1097.0 * (e1**4) / 512.0) * math.sin(8.0 * mu)
    )

    sin_p1 = math.sin(phi1)
    cos_p1 = math.cos(phi1)
    tan_p1 = math.tan(phi1)

    c1 = _WGS84_EP2 * cos_p1 * cos_p1
    t1 = tan_p1 * tan_p1
    n1 = _WGS84_A / math.sqrt(1.0 - e2 * sin_p1 * sin_p1)
    r1 = _WGS84_A * (1.0 - e2) / ((1.0 - e2 * sin_p1 * sin_p1) ** 1.5)
    d = x / (n1 * _UTM_K0)

    lat_rad = phi1 - (n1 * tan_p1 / r1) * (
        (d**2) / 2.0
        - (5.0 + 3.0 * t1 + 10.0 * c1 - 4.0 * c1 * c1 - 9.0 * _WGS84_EP2) * (d**4) / 24.0
        + (61.0 + 90.0 * t1 + 298.0 * c1 + 45.0 * t1 * t1 - 252.0 * _WGS84_EP2 - 3.0 * c1 * c1)
        * (d**6)
        / 720.0
    )
    lon_rad = _UTM44_LON0_RAD + (
        d
        - (1.0 + 2.0 * t1 + c1) * (d**3) / 6.0
        + (5.0 - 2.0 * c1 + 28.0 * t1 - 3.0 * c1 * c1 + 8.0 * _WGS84_EP2 + 24.0 * t1 * t1)
        * (d**5)
        / 120.0
    ) / cos_p1

    return math.degrees(lat_rad), math.degrees(lon_rad)


def polygon_area_and_perimeter_m(ring_xy: list[tuple[float, float]]) -> tuple[float, float]:
    """Return exact planar (area_m2, perimeter_m) for a closed 2D meter ring."""
    area2 = 0.0
    perim = 0.0
    for i in range(len(ring_xy) - 1):
        x1, y1 = ring_xy[i]
        x2, y2 = ring_xy[i + 1]
        area2 += x1 * y2 - x2 * y1
        perim += math.hypot(x2 - x1, y2 - y1)
    return abs(area2) * 0.5, perim


def build_tank_polygon_utm_and_wgs84(
    tank: TankGeoSpec,
    num_vertices: int = 24,
) -> tuple[list[tuple[float, float]], list[list[float]], float, float]:
    """Generate a physically realistic Sri Lankan wewa polygon scaled to exact FSL area.

    Shape: flat/gently bowed earthen bund (wew bemma) facing downstream along
    `bund_azimuth_deg`, with a curved upstream thaulla backwater lobe.
    Returns (utm44n_ring, wgs84_lonlat_ring, exact_area_ha, exact_perimeter_m).
    """
    cx, cy = latlon_to_utm44n(tank.lat, tank.lon)
    # Local frame: +u points downstream (bund direction), +v points cross-valley
    az = math.radians(tank.bund_azimuth_deg)
    ux, uy = math.sin(az), math.cos(az)
    vx, vy = uy, -ux

    # Base unit teardrop/crescent profile (flattened downstream bund at u > 0)
    raw_uv: list[tuple[float, float]] = []
    for k in range(num_vertices):
        theta = 2.0 * math.pi * k / num_vertices
        ct = math.cos(theta)
        st = math.sin(theta)
        # Flatten the downstream bund side (ct > 0) and elongate upstream thaulla lobe (ct < 0)
        if ct >= 0:
            u = 0.62 * (ct**0.85)
            v = 1.05 * st * (1.0 - 0.12 * ct)
        else:
            u = -tank.aspect_ratio * (abs(ct) ** 0.92)
            v = st * (1.0 - 0.30 * abs(ct))
        raw_uv.append((u, v))
    raw_uv.append(raw_uv[0])

    raw_area, _ = polygon_area_and_perimeter_m(raw_uv)
    target_area_m2 = tank.fsl_area_ha * 10_000.0
    scale = math.sqrt(target_area_m2 / raw_area)

    utm_ring: list[tuple[float, float]] = []
    wgs84_ring: list[list[float]] = []
    for u, v in raw_uv:
        ex = cx + scale * (u * ux + v * vx)
        ny = cy + scale * (u * uy + v * vy)
        utm_ring.append((ex, ny))
        lat, lon = utm44n_to_latlon(ex, ny)
        wgs84_ring.append([round(lon, 6), round(lat, 6)])

    # Ensure exact closure in WGS84
    wgs84_ring[-1] = wgs84_ring[0]
    exact_area_m2, exact_perim_m = polygon_area_and_perimeter_m(utm_ring)
    return utm_ring, wgs84_ring, exact_area_m2 / 10_000.0, exact_perim_m


def tank_anchor_points_wgs84(tank: TankGeoSpec) -> dict[str, tuple[float, float]]:
    """Compute exact WGS84 (lat, lon) points for bund, gasgommana, thaulla, and kattakaduwa."""
    cx, cy = latlon_to_utm44n(tank.lat, tank.lon)
    az = math.radians(tank.bund_azimuth_deg)
    ux, uy = math.sin(az), math.cos(az)  # Downstream (+u)
    vx, vy = uy, -ux

    radius_m = math.sqrt(tank.fsl_area_ha * 10_000.0 / math.pi)

    def offset_latlon(du_m: float, dv_m: float) -> tuple[float, float]:
        lat, lon = utm44n_to_latlon(cx + du_m * ux + dv_m * vx, cy + du_m * uy + dv_m * vy)
        return round(lat, 6), round(lon, 6)

    return {
        "bund_crest": offset_latlon(0.68 * radius_m, 0.0),
        "kattakaduwa": offset_latlon(1.12 * radius_m, 0.15 * radius_m),
        "thaulla": offset_latlon(-1.25 * radius_m, 0.0),
        "gasgommana": offset_latlon(-1.58 * radius_m, -0.20 * radius_m),
    }


def point_in_polygon(x: float, y: float, ring_xy: list[tuple[float, float]]) -> bool:
    """Ray-casting point-in-polygon check for a closed ring."""
    inside = False
    n = len(ring_xy) - 1
    for i in range(n):
        x1, y1 = ring_xy[i]
        x2, y2 = ring_xy[i + 1]
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-18) + x1):
            inside = not inside
    return inside


def volume_from_water_area_m3(tank: TankGeoSpec, water_area_ha: float) -> float:
    """Invert IWMI / Arumugam stage-area-volume power law V = V_fsl * (A / A_fsl)^1.5."""
    if water_area_ha <= 0.0:
        return 0.0
    area_ratio = min(1.25, max(0.0, water_area_ha / tank.fsl_area_ha))
    return round(tank.capacity_m3 * (area_ratio**1.5), 1)
