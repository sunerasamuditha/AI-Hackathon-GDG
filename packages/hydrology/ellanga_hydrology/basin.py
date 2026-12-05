"""Basin-scale Ellanga: the real-tank registry, real-weather scenarios and fast basin simulation.

The registry (built by `pipeline/basin`) holds every mapped tank in the Anuradhapura basin study area with
measured geometry, DEM-derived topology and size-based hydraulic estimates. This module turns it into
`TankStaticSpec`s, assembles scenarios from real ERA5 weather (and satellite-observed starting levels when
available) and runs the cascade water-balance model for all tanks at once.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from ellanga_contracts.models import RegimeMode, TankDynamicState, TankId, TankStaticSpec

from ellanga_hydrology.engine import (
    CascadeHydrologyEngine,
    HorizonSimulationResult,
    build_tank_state,
    topological_sort,
)
from ellanga_hydrology.thirappane import area_ha_to_storage_m3, storage_to_level_m

BasinScenarioKey = Literal["ditwah_2025", "yala_2026"]

SCENARIO_META: dict[str, dict[str, Any]] = {
    "ditwah_2025": {
        "title_en": "Cyclone Ditwah, November 2025",
        "window": "ditwah",
        "start": "2025-11-24T00:00",
        "hours": 240,
        "regime": "maha_cyclone",
        "summary_en": (
            "Ten-day hindcast of Cyclone Ditwah over every mapped tank, using real hourly ERA5 rainfall."
        ),
        "default_fill": {"minor": 0.80, "medium": 0.72, "major": 0.68},
        "satellite_before": ("2025-11-01", "2025-11-24"),
    },
    "yala_2026": {
        "title_en": "Yala drought, August–September 2026",
        "window": "yala",
        "start": "2026-08-01T00:00",
        "hours": 1464,
        "regime": "yala_drought",
        "summary_en": (
            "Sixty-one dry days with real ERA5 rainfall and evapotranspiration; how long does water last?"
        ),
        "default_fill": {"minor": 0.42, "medium": 0.50, "major": 0.55},
        "satellite_before": ("2026-07-01", "2026-08-01"),
    },
}


@dataclass
class BasinScenario:
    key: str
    title_en: str
    summary_en: str
    regime: RegimeMode
    start_iso: str
    hours: int
    time_iso: list[str]
    rainfall_mm_hr: dict[TankId, list[float]]
    et0_mm_hr: dict[TankId, list[float]]
    initial_states: dict[TankId, TankDynamicState]
    initial_source: dict[TankId, str]
    basin_rain_mm_hr: list[float] = field(default_factory=list)
    initial_observed: dict[TankId, str | None] = field(default_factory=dict)
    spinup: dict[str, Any] = field(default_factory=dict)


@dataclass
class BasinRegistry:
    raw: dict[str, Any]
    records: dict[TankId, dict[str, Any]]
    specs: dict[TankId, TankStaticSpec]
    order: list[TankId]
    cascades: list[dict[str, Any]]
    weather: dict[str, dict[str, Any]]
    satellite: dict[str, Any] | None
    data_dir: Path

    @classmethod
    def load(cls, data_dir: Path) -> BasinRegistry:
        raw = json.loads((data_dir / "registry.json").read_text(encoding="utf-8"))
        records = {t["id"]: t for t in raw["tanks"]}
        specs = {tid: spec_from_record(rec) for tid, rec in records.items()}
        weather = {}
        for name in ("ditwah", "yala", "recent", "ditwah_forecast"):
            path = data_dir / f"weather_{name}.json"
            if path.is_file():
                weather[name] = json.loads(path.read_text(encoding="utf-8"))
        sat_path = data_dir / "satellite.json"
        satellite = json.loads(sat_path.read_text(encoding="utf-8")) if sat_path.is_file() else None
        return cls(
            raw, records, specs, topological_sort(specs), raw["cascades"], weather, satellite, data_dir
        )

    def cascade_specs(self, cascade_id: str) -> dict[TankId, TankStaticSpec]:
        return {tid: s for tid, s in self.specs.items() if s.cascade_id == cascade_id}

    def series_for(self, window: str, start_iso: str, hours: int, var: str) -> dict[TankId, list[float]]:
        w = self.weather[window]
        times = w["time"]
        i0 = times.index(start_iso)
        if i0 + hours > len(times):
            raise ValueError(f"Weather window '{window}' ends before {hours} h after {start_iso}")
        by_point = [p[var][i0 : i0 + hours] for p in w["points"]]
        return {tid: list(by_point[self.records[tid]["weather_point"]]) for tid in self.specs}


def _samithiya(name: str) -> str:
    base = name.removeprefix("Tank near ").removesuffix(" Wewa").removesuffix(" Tank").removesuffix(" tank")
    return f"{base} Govi Samithiya"


def spec_from_record(rec: Mapping[str, Any]) -> TankStaticSpec:
    p = rec["params"]
    area = float(p["fsl_area_ha"])
    return TankStaticSpec(
        id=rec["id"],
        name_en=rec["name_en"],
        name_si=rec.get("name_si") or rec["name_en"],
        name_ta=rec.get("name_ta") or rec["name_en"],
        tier=p["tier"],
        govi_samithiya_en=_samithiya(rec["name_en"]),
        upstream_ids=list(rec.get("upstream_ids") or []),
        downstream_id=rec.get("downstream_id"),
        fsl_area_ha=area,
        max_depth_m=float(p["max_depth_m"]),
        capacity_m3=float(p["capacity_m3"]),
        dead_storage_m3=float(p["dead_storage_m3"]),
        catchment_km2=max(float(rec["catchment_km2"]), area / 100.0 * 1.2),
        command_ha=float(p["command_ha"]),
        sluice_diameter_mm=int(p["sluice_diameter_mm"]),
        sluice_q_max_m3s=float(p["sluice_q_max_m3s"]),
        sluice_notches=int(p["sluice_notches"]),
        spill_crest_m=float(p["spill_crest_m"]),
        bund_crest_m=float(p["bund_crest_m"]),
        spill_width_m=float(p["spill_width_m"]),
        return_flow_frac=float(p["return_flow_frac"]),
        max_safe_drawdown_m_per_day=float(p["max_safe_drawdown_m_per_day"]),
        lat=float(rec["lat"]),
        lon=float(rec["lon"]),
        downstream_households=int(rec.get("buildings_downstream") or 0),
        has_gated_spillway=bool(p["has_gated_spillway"]),
        sar_weed_risk=p["sar_weed_risk"],
        citation_note="Estimated from measured OSM area (Arumugam 1969; Ponrajah 1984 size classes)",
        cascade_id=rec.get("cascade_id"),
        size_class=rec.get("size_class"),
        elevation_m=rec.get("elevation_m"),
        buildings_downstream=rec.get("buildings_downstream"),
        provenance=dict(rec.get("provenance") or {}),
    )


# s1_history: passes before the Ditwah replay; s1_live: passes fetched while the server runs
RADAR_KEYS = ("s1_history", "s1_ditwah", "s1_yala", "s1_recent", "s1_live")
RADAR_MIN_AREA_HA = 4.0  # about 400 Sentinel-1 pixels; smaller tanks are too noisy for radar
COLOMBO = timedelta(hours=5, minutes=30)


def radar_full_extent_ha(
    registry: BasinRegistry,
    tid: TankId,
    before: str | None = None,
    keys: Sequence[str] = RADAR_KEYS,
) -> float | None:
    """The largest water area Sentinel-1 has seen for a tank: its full extent as radar sees it.

    `before` (local ISO time): only passes up to that hour count, so a replay sizes its tanks from what was
    known before it starts and never from the flood it replays or anything after it. Capped at the mapped
    water-spread area, so wet fields around an overflowing tank never set its "full" extent.
    """
    sat = registry.satellite or {}
    vals = [
        o["water_ha"]
        for k in keys
        for o in sat.get(k, {}).get(tid, [])
        if before is None or _local_hour_after(o["time"]) <= before
    ]
    best = min(max(vals, default=0.0), registry.specs[tid].fsl_area_ha)
    return best if best > 0 else None


def observed_fill(
    registry: BasinRegistry, tid: TankId, start: str, end: str, before: str | None = None
) -> tuple[float, str] | None:
    """Latest radar-observed fill in [start, end): (water area / full radar extent, pass time in UTC).

    Dividing by the tank's own largest radar-seen extent cancels the steady biases of radar water mapping:
    floating plants read as dry land and wet fields beside a tank read as water. Tanks under
    RADAR_MIN_AREA_HA return None. Only passes up to `before` (the replay start) are used, both for the
    reading and for the full extent, so a replay never sees the future.
    """
    if not registry.satellite or registry.specs[tid].fsl_area_ha < RADAR_MIN_AREA_HA:
        return None
    full = radar_full_extent_ha(registry, tid, before)
    if full is None:
        return None
    best: tuple[str, float] | None = None
    for key in RADAR_KEYS:
        for obs in registry.satellite.get(key, {}).get(tid, []):
            t = obs["time"][:10]
            if start <= t < end and (best is None or obs["time"] > best[0]):
                best = (obs["time"], obs["water_ha"] / full)
    return None if best is None else (max(0.05, min(1.0, best[1])), best[0])


def _local_hour_after(pass_utc: str) -> str:
    """'2025-11-14T00:25Z' -> '2025-11-14T06:00' (the next whole hour in Sri Lanka time)."""
    t = datetime.strptime(pass_utc, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC) + COLOMBO
    t = t.replace(tzinfo=None, second=0, microsecond=0)
    if t.minute:
        t = t.replace(minute=0) + timedelta(hours=1)
    return t.isoformat(timespec="minutes")


def _initial_fractions(
    registry: BasinRegistry, meta: Mapping[str, Any]
) -> tuple[dict[TankId, float], dict[TankId, str], dict[TankId, str | None], str | None]:
    """Fill fraction (of full water-spread area) per tank from the last radar pass before the replay.

    Tanks too small for radar take the median of the tanks radar can see; without any satellite data the
    scenario's assumed fills are used. Returns fractions, sources, pass times and the common pass time.
    """
    sb, se = meta["satellite_before"]
    observed = {tid: observed_fill(registry, tid, sb, se, meta["start"]) for tid in registry.specs}
    seen = sorted(v[0] for v in observed.values() if v)
    median_seen = seen[len(seen) // 2] if len(seen) >= 10 else None
    passes = Counter(v[1] for v in observed.values() if v)
    common = passes.most_common(1)[0][0] if passes else None
    fracs: dict[TankId, float] = {}
    sources: dict[TankId, str] = {}
    when: dict[TankId, str | None] = {}
    for tid, spec in registry.specs.items():
        obs = observed[tid]
        if obs is not None:
            fracs[tid], sources[tid], when[tid] = obs[0], "satellite", obs[1]
        elif median_seen is not None:
            fracs[tid], sources[tid], when[tid] = median_seen, "satellite_median", common
        else:
            assumed = meta["default_fill"][spec.size_class or "minor"]
            fracs[tid], sources[tid], when[tid] = assumed, "assumed", None
    return fracs, sources, when, common


def _states_from_fractions(
    registry: BasinRegistry,
    fracs: Mapping[TankId, float],
    timestamp_iso: str,
    rain0: Mapping[TankId, float],
    regime: RegimeMode,
) -> dict[TankId, TankDynamicState]:
    out = {}
    for tid, spec in registry.specs.items():
        frac = fracs[tid]
        storage = (
            area_ha_to_storage_m3(spec, frac * spec.fsl_area_ha) if frac <= 1.0 else spec.capacity_m3 * frac
        )
        out[tid] = build_tank_state(
            spec=spec,
            timestamp_iso=timestamp_iso + ":00+05:30",
            storage_m3=storage,
            rainfall_mm_hr=rain0[tid],
            regime=regime,
            bund_fragility_rho=0.12,
        )
    return out


def build_scenario(registry: BasinRegistry, key: str) -> BasinScenario:
    return build_scenario_from_meta(registry, key, SCENARIO_META[key])


def build_scenario_from_meta(registry: BasinRegistry, key: str, meta: Mapping[str, Any]) -> BasinScenario:
    """A scenario from its description: weather window, start, length, regime and satellite window.

    Used for the two replays (SCENARIO_META) and for Live mode, whose weather window ("live") holds the
    rain since the last radar pass followed by today's forecast.
    """
    start, hours, window = meta["start"], int(meta["hours"]), meta["window"]
    rain = registry.series_for(window, start, hours, "precipitation_mm")
    et0 = registry.series_for(window, start, hours, "et0_mm")
    t0 = datetime.fromisoformat(start)
    time_iso = [(t0 + timedelta(hours=h)).isoformat(timespec="minutes") for h in range(hours + 1)]
    fracs, sources, observed_at, common = _initial_fractions(registry, meta)
    pts = registry.weather[window]["points"]
    wtimes = registry.weather[window]["time"]
    i0 = wtimes.index(start)
    basin_rain = [round(sum(p["precipitation_mm"][i0 + h] for p in pts) / len(pts), 2) for h in range(hours)]

    # Radar sees the tanks some days before the replay starts: run the model forward over the real rain of
    # those days (no gate releases) so the replay starts from where the water actually was.
    spinup: dict[str, Any] = {}
    spin_from = _local_hour_after(common) if common else None
    if spin_from and spin_from < start and spin_from in wtimes:
        spin_hours = int((t0 - datetime.fromisoformat(spin_from)).total_seconds() // 3600)
        s_rain = registry.series_for(window, spin_from, spin_hours, "precipitation_mm")
        s_et0 = registry.series_for(window, spin_from, spin_hours, "et0_mm")
        s_states = _states_from_fractions(
            registry, fracs, spin_from, {tid: s_rain[tid][0] for tid in registry.specs}, meta["regime"]
        )
        warm = BasinScenario(
            f"{key}-spinup", "", "", meta["regime"], spin_from, spin_hours, [], s_rain, s_et0, s_states, {}
        )
        final = simulate(registry, warm).final_states
        states = {
            tid: build_tank_state(
                spec=spec,
                timestamp_iso=start + ":00+05:30",
                storage_m3=final[tid].storage_m3,
                rainfall_mm_hr=rain[tid][0],
                regime=meta["regime"],
                bund_fragility_rho=0.12,
            )
            for tid, spec in registry.specs.items()
        }
        j0 = wtimes.index(spin_from)
        spinup = {
            "radar_pass_utc": common,
            "from": spin_from,
            "hours": spin_hours,
            "basin_rain_mm": round(
                sum(sum(p["precipitation_mm"][j0 : j0 + spin_hours]) for p in pts) / len(pts), 1
            ),
            "median_fill_at_pass_pct": round(100 * sorted(fracs.values())[len(fracs) // 2], 1),
        }
    else:
        states = _states_from_fractions(
            registry, fracs, start, {tid: rain[tid][0] for tid in registry.specs}, meta["regime"]
        )
    return BasinScenario(
        key,
        meta["title_en"],
        meta["summary_en"],
        meta["regime"],
        start,
        hours,
        time_iso,
        rain,
        et0,
        states,
        sources,
        basin_rain,
        observed_at,
        spinup,
    )


def simulate(
    registry: BasinRegistry,
    scenario: BasinScenario,
    notch_schedule: Mapping[TankId, int | Sequence[int]] | None = None,
    *,
    tank_ids: Sequence[TankId] | None = None,
    initial_states: Mapping[TankId, TankDynamicState] | None = None,
) -> HorizonSimulationResult:
    """Run the cascade model over the scenario for the whole basin (or a closed subset of cascades)."""
    ids = list(tank_ids) if tank_ids is not None else list(registry.order)
    specs = {tid: registry.specs[tid] for tid in ids}
    for tid, s in specs.items():  # keep the subset closed: drop links that leave it
        if s.downstream_id and s.downstream_id not in specs:
            specs[tid] = s.model_copy(update={"downstream_id": None})
        if any(u not in specs for u in s.upstream_ids):
            specs[tid] = specs[tid].model_copy(
                update={"upstream_ids": [u for u in s.upstream_ids if u in specs]}
            )
    engine = CascadeHydrologyEngine(specs)
    states = initial_states or scenario.initial_states
    notches = {tid: (notch_schedule or {}).get(tid, 0) for tid in ids}
    return engine.run_horizon(
        initial_states={tid: states[tid] for tid in ids},
        rainfall_series_mm_hr={tid: scenario.rainfall_mm_hr[tid] for tid in ids},
        sluice_notches_by_tank=notches,
        regime=scenario.regime,
        dt_hours=1.0,
        evap_series_mm_hr={tid: scenario.et0_mm_hr[tid] for tid in ids},
        record_states=False,
        substeps_high=8,  # with the implicit spill step this is within ~2 cm of a 96-step reference
        substeps_low=1,
    )


def fill_series_pct(
    registry: BasinRegistry, result: HorizonSimulationResult, every: int = 1
) -> dict[TankId, list[float]]:
    out = {}
    for tid, series in result.storage_series_m3.items():
        cap = registry.specs[tid].capacity_m3
        out[tid] = [round(100.0 * v / cap, 1) for v in series[::every]]
    return out


def freeboard_series_m(
    registry: BasinRegistry, result: HorizonSimulationResult, every: int = 1
) -> dict[TankId, list[float]]:
    out = {}
    for tid, series in result.storage_series_m3.items():
        spec = registry.specs[tid]
        out[tid] = [round(spec.bund_crest_m - storage_to_level_m(spec, v), 3) for v in series[::every]]
    return out


def peak_24h(values: Sequence[float]) -> float:
    if len(values) <= 24:
        return float(sum(values))
    window = sum(values[:24])
    best = window
    for i in range(24, len(values)):
        window += values[i] - values[i - 24]
        best = max(best, window)
    return round(best, 1)


def irrigation_demand_m3s(spec: TankStaticSpec, mm_per_day: float = 6.0) -> float:
    """Typical paddy/OFC field demand over the command area (m3/s) for a demand-driven baseline."""
    return spec.command_ha * 10_000.0 * mm_per_day / 1000.0 / 86_400.0


def demand_notch(spec: TankStaticSpec, mm_per_day: float = 6.0) -> int:
    q = irrigation_demand_m3s(spec, mm_per_day)
    return max(1, min(spec.sluice_notches, math.ceil(spec.sluice_notches * q / spec.sluice_q_max_m3s)))
