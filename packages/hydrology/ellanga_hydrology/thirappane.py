"""Thirappane 6-Tank Cascade physical specifications and hydraulic bathymetry helpers.

Grounded in:
- IWMI Research Report 48 (Jayatilaka et al., 2001) & Jayatilaka et al. (2003, J. Hydrology 273:81-102)
- Arumugam (1969) shallow minor-tank storage identity: V = 0.4 * A_FSL * d_max
- Ponrajah (1984) Sri Lanka Department of Irrigation design standards for minor-tank sorowwa
  barrels and ungated wana broad-crested weirs.
"""

from __future__ import annotations

import math

from ellanga_contracts.models import TankId, TankStaticSpec

GRAVITY_M_S2 = 9.81
WEIR_COEFF_CW = 1.70  # SI broad-crested masonry/rock wana spillway coefficient (m^0.5 / s)
ORIFICE_CD = 0.61  # Sharp-edged bisokotuwa / masonry sorowwa barrel discharge coefficient
SLUICE_INVERT_DEPTH_FRAC = 0.12  # Physical sorowwa barrel invert height as fraction of max_depth_m
SURCHARGE_AREA_EXPANSION_SLOPE = 0.15  # Gentle peripheral backwater spread above FSL

TOPOLOGICAL_ORDER: list[TankId] = [
    "badugama",
    "vendarankulama",
    "bulankulama",
    "meegassegama",
    "alisthana",
    "thirappane",
]


def _arumugam_capacity_m3(fsl_area_ha: float, max_depth_m: float) -> float:
    """Exact Arumugam shallow dry-zone tank capacity V = 0.4 * At * d (m^3)."""
    return round(0.4 * (fsl_area_ha * 10_000.0) * max_depth_m, 2)


def _dead_storage_m3(capacity_m3: float) -> float:
    """Hard 12% Kattakaduwa ecological & domestic drinking-well reserve floor (m^3)."""
    return round(0.12 * capacity_m3, 2)


_BADUGAMA_CAP = _arumugam_capacity_m3(2.5, 2.44)  # 24,400.0 m^3
_VENDARANKULAMA_CAP = _arumugam_capacity_m3(6.6, 3.20)  # 84,480.0 m^3
_BULANKULAMA_CAP = _arumugam_capacity_m3(10.4, 3.65)  # 151,840.0 m^3
_MEEGASSEGAMA_CAP = _arumugam_capacity_m3(29.0, 3.64)  # 422,240.0 m^3
_ALISTHANA_CAP = _arumugam_capacity_m3(14.5, 3.10)  # 179,800.0 m^3
_THIRAPPANE_CAP = _arumugam_capacity_m3(68.0, 4.40)  # 1,196,800.0 m^3

THIRAPPANE_TANKS: dict[TankId, TankStaticSpec] = {
    "badugama": TankStaticSpec(
        id="badugama",
        name_en="Badugama Wewa",
        name_si="බදුගම වැව",
        name_ta="பதுகம குளம்",
        tier="minor_dad",
        govi_samithiya_en="Badugama Govi Samithiya",
        upstream_ids=[],
        downstream_id="vendarankulama",
        fsl_area_ha=2.5,
        max_depth_m=2.44,
        capacity_m3=_BADUGAMA_CAP,
        dead_storage_m3=_dead_storage_m3(_BADUGAMA_CAP),
        catchment_km2=1.15,
        command_ha=7.5,
        sluice_diameter_mm=150,
        sluice_q_max_m3s=0.069,
        sluice_notches=4,
        spill_crest_m=2.44,
        bund_crest_m=3.29,
        spill_width_m=8.0,
        return_flow_frac=0.08,
        max_safe_drawdown_m_per_day=0.35,
        lat=8.2485,
        lon=80.5045,
        downstream_households=38,
        has_gated_spillway=False,
        sar_weed_risk="high",
        citation_note=(
            "IWMI RR-48 Thirappane headwater minor tank (2.5 ha mixed-pixel SAR weed stress test); "
            "Arumugam V=0.4*At*d; Ponrajah 1984 150 mm sorowwa cap 0.069 m3/s"
        ),
    ),
    "vendarankulama": TankStaticSpec(
        id="vendarankulama",
        name_en="Vendarankulama Wewa",
        name_si="වෙන්දරන්කුලම වැව",
        name_ta="வெந்தரன்குளம்",
        tier="minor_dad",
        govi_samithiya_en="Vendarankulama Govi Samithiya",
        upstream_ids=["badugama"],
        downstream_id="bulankulama",
        fsl_area_ha=6.6,
        max_depth_m=3.20,
        capacity_m3=_VENDARANKULAMA_CAP,
        dead_storage_m3=_dead_storage_m3(_VENDARANKULAMA_CAP),
        catchment_km2=2.05,
        command_ha=16.0,
        sluice_diameter_mm=225,
        sluice_q_max_m3s=0.154,
        sluice_notches=4,
        spill_crest_m=3.20,
        bund_crest_m=4.10,
        spill_width_m=12.0,
        return_flow_frac=0.09,
        max_safe_drawdown_m_per_day=0.35,
        lat=8.2390,
        lon=80.5110,
        downstream_households=64,
        has_gated_spillway=False,
        sar_weed_risk="moderate",
        citation_note=(
            "IWMI RR-48 Thirappane upper-mid minor tank; Arumugam V=0.4*At*d; "
            "Ponrajah 1984 225 mm sorowwa cap 0.154 m3/s"
        ),
    ),
    "bulankulama": TankStaticSpec(
        id="bulankulama",
        name_en="Bulankulama Wewa",
        name_si="බුලන්කුලම වැව",
        name_ta="புலன்குளம்",
        tier="minor_dad",
        govi_samithiya_en="Bulankulama Govi Samithiya",
        upstream_ids=["vendarankulama"],
        downstream_id="meegassegama",
        fsl_area_ha=10.4,
        max_depth_m=3.65,
        capacity_m3=_BULANKULAMA_CAP,
        dead_storage_m3=_dead_storage_m3(_BULANKULAMA_CAP),
        catchment_km2=2.60,
        command_ha=24.0,
        sluice_diameter_mm=225,
        sluice_q_max_m3s=0.154,
        sluice_notches=4,
        spill_crest_m=3.65,
        bund_crest_m=4.60,
        spill_width_m=15.0,
        return_flow_frac=0.10,
        max_safe_drawdown_m_per_day=0.35,
        lat=8.2305,
        lon=80.5185,
        downstream_households=88,
        has_gated_spillway=False,
        sar_weed_risk="moderate",
        citation_note=(
            "IWMI RR-48 Thirappane mid-valley minor tank; Arumugam V=0.4*At*d; "
            "Ponrajah 1984 225 mm sorowwa cap 0.154 m3/s"
        ),
    ),
    "meegassegama": TankStaticSpec(
        id="meegassegama",
        name_en="Meegassegama Wewa",
        name_si="මීගස්සේගම වැව",
        name_ta="மீகஸ்ஸேகம குளம்",
        tier="minor_dad",
        govi_samithiya_en="Meegassegama Govi Samithiya",
        upstream_ids=["bulankulama"],
        downstream_id="alisthana",
        fsl_area_ha=29.0,
        max_depth_m=3.64,
        capacity_m3=_MEEGASSEGAMA_CAP,
        dead_storage_m3=_dead_storage_m3(_MEEGASSEGAMA_CAP),
        catchment_km2=4.85,
        command_ha=52.0,
        sluice_diameter_mm=300,
        sluice_q_max_m3s=0.275,
        sluice_notches=4,
        spill_crest_m=3.64,
        bund_crest_m=4.64,
        spill_width_m=22.0,
        return_flow_frac=0.125,
        max_safe_drawdown_m_per_day=0.32,
        lat=8.2210,
        lon=80.5260,
        downstream_households=145,
        has_gated_spillway=False,
        sar_weed_risk="moderate",
        citation_note=(
            "IWMI RR-48 Thirappane major minor-tank node (12.5% paddy return flow); "
            "Arumugam V=0.4*At*d; Ponrajah 1984 300 mm sorowwa cap 0.275 m3/s"
        ),
    ),
    "alisthana": TankStaticSpec(
        id="alisthana",
        name_en="Alisthana Wewa",
        name_si="අලිස්තාන වැව",
        name_ta="அலிஸ்தான குளம்",
        tier="minor_dad",
        govi_samithiya_en="Alisthana Govi Samithiya",
        upstream_ids=["meegassegama"],
        downstream_id="thirappane",
        fsl_area_ha=14.5,
        max_depth_m=3.10,
        capacity_m3=_ALISTHANA_CAP,
        dead_storage_m3=_dead_storage_m3(_ALISTHANA_CAP),
        catchment_km2=2.80,
        command_ha=28.5,
        sluice_diameter_mm=225,
        sluice_q_max_m3s=0.154,
        sluice_notches=4,
        spill_crest_m=3.10,
        bund_crest_m=4.00,
        spill_width_m=16.0,
        return_flow_frac=0.028,
        max_safe_drawdown_m_per_day=0.35,
        lat=8.2125,
        lon=80.5355,
        downstream_households=96,
        has_gated_spillway=False,
        sar_weed_risk="low",
        citation_note=(
            "IWMI RR-48 Thirappane side-valley lower node (2.8% paddy return flow); "
            "Arumugam V=0.4*At*d; Ponrajah 1984 225 mm sorowwa cap 0.154 m3/s"
        ),
    ),
    "thirappane": TankStaticSpec(
        id="thirappane",
        name_en="Thirappane Maha Wewa",
        name_si="තිරප්පනේ වැව",
        name_ta="திரப்பனை குளம்",
        tier="collector_gated",
        govi_samithiya_en="Thirappane Maha Wewa Govi Samithiya",
        upstream_ids=["alisthana"],
        downstream_id=None,
        fsl_area_ha=68.0,
        max_depth_m=4.40,
        capacity_m3=_THIRAPPANE_CAP,
        dead_storage_m3=_dead_storage_m3(_THIRAPPANE_CAP),
        catchment_km2=6.95,
        command_ha=148.0,
        sluice_diameter_mm=900,
        sluice_q_max_m3s=3.20,
        sluice_notches=6,
        spill_crest_m=4.40,
        bund_crest_m=5.60,
        spill_width_m=38.0,
        return_flow_frac=0.0,
        max_safe_drawdown_m_per_day=0.40,
        lat=8.2035,
        lon=80.5465,
        downstream_households=340,
        has_gated_spillway=True,
        sar_weed_risk="low",
        citation_note=(
            "IWMI RR-48 Thirappane terminal gated collector (~1.20 MCM); "
            "Arumugam V=0.4*At*d; gated sluice + regulator discharge cap 3.20 m3/s"
        ),
    ),
}


def get_tank_specs_ordered() -> list[TankStaticSpec]:
    """Return all 6 Thirappane tank specs in strict upstream-to-downstream topological order."""
    return [THIRAPPANE_TANKS[tid] for tid in TOPOLOGICAL_ORDER]


def storage_to_level_m(spec: TankStaticSpec, storage_m3: float) -> float:
    """Convert tank storage (m^3) to water depth above bed (m).

    Uses the C^1-continuous shallow saucer bathymetry consistent with Arumugam's
    V = 0.4 * A_FSL * d_max identity:
      - Below FSL (V <= V_FSL): h = d_max * (V / V_FSL)^0.4  (since dV/dh = A(h) = A_FSL*(h/d_max)^1.5)
      - Above FSL (V > V_FSL):  h = d_max + (V - V_FSL) / A_FSL_m2  (matching dV/dh = A_FSL at FSL)
    """
    if storage_m3 <= 0.0:
        return 0.0
    if storage_m3 <= spec.capacity_m3:
        return spec.max_depth_m * ((storage_m3 / spec.capacity_m3) ** 0.4)
    fsl_area_m2 = spec.fsl_area_ha * 10_000.0
    return spec.max_depth_m + (storage_m3 - spec.capacity_m3) / fsl_area_m2


def level_m_to_storage_m3(spec: TankStaticSpec, level_m: float) -> float:
    """Exact inverse of storage_to_level_m: water depth above bed (m) -> storage (m^3)."""
    if level_m <= 0.0:
        return 0.0
    if level_m <= spec.max_depth_m:
        return spec.capacity_m3 * ((level_m / spec.max_depth_m) ** 2.5)
    fsl_area_m2 = spec.fsl_area_ha * 10_000.0
    return spec.capacity_m3 + fsl_area_m2 * (level_m - spec.max_depth_m)


def storage_to_area_ha(spec: TankStaticSpec, storage_m3: float) -> float:
    """Convert tank storage (m^3) to wetted surface area (ha).

    Below FSL: A(V) = A_FSL * (V / V_FSL)^0.6  (exact derivative consistency with V = 0.4 * A_FSL * d_max).
    Above FSL: gentle peripheral backwater expansion A(V) = A_FSL * (1 + 0.15 * (V - V_FSL) / V_FSL).
    """
    if storage_m3 <= 0.0:
        return 0.0
    if storage_m3 <= spec.capacity_m3:
        return spec.fsl_area_ha * ((storage_m3 / spec.capacity_m3) ** 0.6)
    surcharge_frac = (storage_m3 - spec.capacity_m3) / spec.capacity_m3
    return spec.fsl_area_ha * (1.0 + SURCHARGE_AREA_EXPANSION_SLOPE * surcharge_frac)


def area_ha_to_storage_m3(spec: TankStaticSpec, area_ha: float) -> float:
    """Exact inverse of storage_to_area_ha: water-surface area (ha) -> storage (m^3).

    Used for Sentinel-1C/1D SAR water-mask surface-area-to-volume conversion.
    """
    if area_ha <= 0.0:
        return 0.0
    if area_ha <= spec.fsl_area_ha:
        return spec.capacity_m3 * ((area_ha / spec.fsl_area_ha) ** (5.0 / 3.0))
    excess_ratio = (area_ha / spec.fsl_area_ha) - 1.0
    return spec.capacity_m3 * (1.0 + excess_ratio / SURCHARGE_AREA_EXPANSION_SLOPE)


def orifice_discharge_m3s(spec: TankStaticSpec, level_m: float, notch: int) -> float:
    """Physical sorowwa / gated-sluice orifice discharge (m^3/s), strictly capped at sluice_q_max_m3s.

    Models Torricelli barrel flow Q = Cd * A_pipe * f * sqrt(2*g*H) bounded by the
    Ponrajah (1984) friction-adjusted head-discharge envelope and physical sluice_q_max_m3s.
    """
    if notch <= 0 or level_m <= 0.0:
        return 0.0
    invert_m = SLUICE_INVERT_DEPTH_FRAC * spec.max_depth_m
    head_m = level_m - invert_m
    if head_m <= 0.0:
        return 0.0

    effective_notch = min(notch, spec.sluice_notches)
    opening_frac = effective_notch / spec.sluice_notches
    ref_head_m = max(spec.max_depth_m - invert_m, 0.1)

    diameter_m = spec.sluice_diameter_mm / 1000.0
    pipe_area_m2 = math.pi * (0.5 * diameter_m) ** 2
    torricelli_q = ORIFICE_CD * pipe_area_m2 * math.sqrt(2.0 * GRAVITY_M_S2 * head_m)
    ponrajah_envelope_q = spec.sluice_q_max_m3s * math.sqrt(head_m / ref_head_m)

    full_open_q = min(torricelli_q, ponrajah_envelope_q, spec.sluice_q_max_m3s)
    return min(opening_frac * full_open_q, spec.sluice_q_max_m3s)


def spillway_weir_m3s(spec: TankStaticSpec, level_m: float) -> float:
    """Ungated wana / spillway broad-crested weir overflow Q = C_w * L * (h - h_FSL)^(3/2) (m^3/s)."""
    head_over_crest_m = level_m - spec.spill_crest_m
    if head_over_crest_m <= 0.0:
        return 0.0
    return WEIR_COEFF_CW * spec.spill_width_m * (head_over_crest_m**1.5)


def spill_volume_m3(spec: TankStaticSpec, storage_m3: float, dt_s: float) -> float:
    """Spill volume over one step from the exact solution of weir recession (stable for any step).

    Above full supply level the stage is linear in storage, so with y the head over the wana crest,
    dy/dt = -(C_w L / A) y^1.5 integrates to y(t) = y0 / (1 + 0.5 (C_w L / A) sqrt(y0) t)^2. An explicit
    update on a small tank with a wide spillway can drain the whole surplus in one step and send an
    artificial pulse down the cascade; the closed form cannot overshoot and never drains below FSL.
    """
    excess = storage_m3 - spec.capacity_m3
    if excess <= 0.0 or dt_s <= 0.0 or spec.spill_width_m <= 0.0:
        return 0.0
    area_m2 = max(spec.fsl_area_ha * 10_000.0, 1.0)
    offset_m = spec.max_depth_m - spec.spill_crest_m  # head at FSL (0 when the crest is at FSL)
    head0 = excess / area_m2 + offset_m
    if head0 <= 0.0:
        return 0.0
    rate = WEIR_COEFF_CW * spec.spill_width_m / area_m2
    head1 = head0 / (1.0 + 0.5 * rate * math.sqrt(head0) * dt_s) ** 2
    left = max(0.0, (head1 - offset_m) * area_m2)
    return max(0.0, excess - left)


def spill_volume_implicit_m3(spec: TankStaticSpec, storage_m3: float, dt_s: float) -> float:
    """Spill volume over one step when the step's inflow arrives during the step (backward Euler).

    `storage_m3` already holds the step's inflow. Solves x + C_w L dt (x/A + offset)^1.5 = excess for the
    surplus x left above FSL at the end of the step, so the spill is the weir flow at the end-of-step level.
    Unlike adding all the inflow first and letting it recede (spill_volume_m3), this reaches the true
    equilibrium head under steady inflow at any step length: on a small tank with a large inflow the
    split scheme reads the level after the recession and can understate the peak by tens of centimetres.
    Mass is conserved exactly (spill = excess - x); the iteration is Newton on a convex increasing function,
    started from the right of the root, so it converges monotonically in a few steps.
    """
    excess = storage_m3 - spec.capacity_m3
    if excess <= 0.0 or dt_s <= 0.0 or spec.spill_width_m <= 0.0:
        return 0.0
    area_m2 = max(spec.fsl_area_ha * 10_000.0, 1.0)
    offset_m = max(0.0, spec.max_depth_m - spec.spill_crest_m)
    k = WEIR_COEFF_CW * spec.spill_width_m * dt_s
    x = excess
    for _ in range(40):
        head = x / area_m2 + offset_m
        g = x + k * head**1.5 - excess
        if g <= 1e-7 * excess:
            break
        x = max(0.0, x - g / (1.0 + 1.5 * k * math.sqrt(head) / area_m2))
        if x == 0.0:
            break
    return max(0.0, excess - x)
