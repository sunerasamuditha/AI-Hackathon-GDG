"""BasinService: cached registry, scenario plans and per-tank detail for the Ellanga API.

Scenario results are deterministic for a given dataset and planner version, so they are computed once,
cached in memory and on disk (keyed by a fingerprint of the data files and model code), and served
instantly afterwards.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from ellanga_hydrology.basin import SCENARIO_META, BasinRegistry, BasinScenario, build_scenario

from ellanga_api.basin.planning import PLANNER_VERSION, drought_plan, flood_plan

log = logging.getLogger("ellanga.basin")

STATIC_FIELDS = (
    "id",
    "name_en",
    "name_si",
    "name_ta",
    "name_source",
    "nearest_place",
    "lat",
    "lon",
    "elevation_m",
    "size_class",
    "area_ha",
    "catchment_km2",
    "total_catchment_km2",
    "downstream_id",
    "upstream_ids",
    "cascade_id",
    "buildings_downstream",
    "jrc_occurrence_pct",
    "land_cover_1km",
)
PARAM_FIELDS = (
    "capacity_m3",
    "max_depth_m",
    "dead_storage_m3",
    "sluice_diameter_mm",
    "sluice_q_max_m3s",
    "sluice_notches",
    "spill_width_m",
    "command_ha",
    "has_gated_spillway",
    "tier",
)


def _simplify(points: list[list[float]], tol: float) -> list[list[float]]:
    """Douglas-Peucker line simplification (iterative), tolerance in degrees."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = points[a], points[b]
        dx, dy = x2 - x1, y2 - y1
        norm = (dx * dx + dy * dy) ** 0.5 or 1e-12
        best, idx = 0.0, -1
        for i in range(a + 1, b):
            x0, y0 = points[i]
            d = abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / norm
            if d > best:
                best, idx = d, i
        if idx > 0 and best > tol:
            keep[idx] = True
            stack.extend(((a, idx), (idx, b)))
    return [p for p, k in zip(points, keep, strict=True) if k]


class BasinService:
    def __init__(self, data_dir: Path, cache_dir: Path) -> None:
        self.data_dir = data_dir
        self.cache_dir = cache_dir
        self.registry = BasinRegistry.load(data_dir)
        self._scenarios: dict[str, BasinScenario] = {}
        self._results: dict[str, dict[str, Any]] = {}
        self._live: dict[str, Any] | None = None  # Live mode: set by LiveService every few hours
        self._lock = threading.Lock()
        self._key_locks: dict[str, threading.Lock] = {}
        self.fingerprint = self._fingerprint()

    def _fingerprint(self) -> str:
        """Hash of the data files and of the model code, so a change to either recomputes the plans."""
        import ellanga_contracts.models as cm
        import ellanga_hydrology.basin as hb
        import ellanga_hydrology.engine as he
        import ellanga_hydrology.thirappane as ht
        import ellanga_optimizer.solver as os_

        from ellanga_api.basin import planning

        h = hashlib.sha1(PLANNER_VERSION.encode())
        for name in sorted(p.name for p in self.data_dir.glob("*.json")):
            h.update(name.encode())
            h.update((self.data_dir / name).read_bytes())
        for mod in (planning, hb, he, ht, os_, cm):
            h.update(Path(mod.__file__ or "").read_bytes())
        return h.hexdigest()[:12]

    # ---- scenarios ---------------------------------------------------------------------------------

    # ---- live mode ---------------------------------------------------------------------------------------

    LIVE_NOT_READY = (
        "Live mode is still being prepared: it needs today's weather and the latest radar data. "
        "Try again in a minute."
    )

    def set_live(self, scenario: BasinScenario, result: dict[str, Any], info: dict[str, Any]) -> None:
        with self._lock:
            self._live = {"scenario": scenario, "result": result, "info": info}

    @property
    def live_info(self) -> dict[str, Any] | None:
        live = self._live
        return live["info"] if live else None

    # ---- scenarios ---------------------------------------------------------------------------------

    def scenario(self, key: str) -> BasinScenario:
        if key == "live":
            live = self._live
            if live is None:
                raise KeyError(self.LIVE_NOT_READY)
            return live["scenario"]
        if key not in SCENARIO_META:
            raise KeyError(f"Unknown scenario '{key}'. Choose one of: {', '.join(SCENARIO_META)}")
        with self._lock:
            if key not in self._scenarios:
                self._scenarios[key] = build_scenario(self.registry, key)
            return self._scenarios[key]

    def result(self, key: str) -> dict[str, Any]:
        if key == "live":
            live = self._live
            if live is None:
                raise KeyError(self.LIVE_NOT_READY)
            return live["result"]
        sc = self.scenario(key)
        with self._lock:
            if key in self._results:
                return self._results[key]
            key_lock = self._key_locks.setdefault(key, threading.Lock())
        with key_lock:  # one computation per scenario: concurrent first requests wait for it
            with self._lock:
                if key in self._results:
                    return self._results[key]
            cache = self.cache_dir / f"plan-{key}-{self.fingerprint}.json"
            data = None
            if cache.is_file():
                try:
                    data = json.loads(cache.read_text(encoding="utf-8"))
                except (OSError, ValueError):  # half-written or corrupt: compute it again
                    log.warning("plan cache %s unreadable; recomputing", cache)
            if data is None:
                log.info("computing basin plan for %s (%d tanks)", key, len(self.registry.specs))
                data = (
                    flood_plan(self.registry, sc)
                    if sc.regime == "maha_cyclone"
                    else drought_plan(self.registry, sc)
                )
                try:  # write beside the target, then rename: readers never see a partial file
                    self.cache_dir.mkdir(parents=True, exist_ok=True)
                    with tempfile.NamedTemporaryFile(
                        "w", encoding="utf-8", dir=self.cache_dir, suffix=".tmp", delete=False
                    ) as fh:
                        json.dump(data, fh)
                    os.replace(fh.name, cache)
                except OSError:
                    log.warning("could not write plan cache %s", cache)
            with self._lock:
                self._results[key] = data
            return data

    def warm(self) -> None:
        for key in SCENARIO_META:
            try:
                self.result(key)
            except Exception:  # never crash the server over a warm-up failure
                log.exception("warm-up failed for %s", key)

    # ---- payloads ----------------------------------------------------------------------------------

    def registry_payload(self) -> dict[str, Any]:
        raw = self.registry.raw
        tanks = []
        for rec in raw["tanks"]:
            item = {k: rec.get(k) for k in STATIC_FIELDS}
            item["params"] = {k: rec["params"].get(k) for k in PARAM_FIELDS}
            tanks.append(item)
        return {
            "fingerprint": self.fingerprint,
            "study_area": raw["study_area"],
            "counts": raw["counts"],
            "topology_source": raw["topology_source"],
            "earth_engine": raw["earth_engine"],
            "satellite": self.registry.satellite is not None,
            "sources": raw["sources"],
            "cascades": raw["cascades"],
            "tanks": tanks,
        }

    def geometry_payload(self) -> dict[str, Any]:
        return json.loads((self.data_dir / "tanks_map.geojson").read_text(encoding="utf-8"))

    def flows_payload(self) -> dict[str, Any]:
        """Measured drainage paths (MERIT Hydro flow tracing in Earth Engine) from each tank to the next tank
        downstream, or about 10 km towards the river when nothing downstream can take its water."""
        feats = []
        for rec in self.registry.raw["tanks"]:
            pts = ([rec["outlet"]] if rec.get("outlet") else []) + list(rec.get("flow_path") or [])
            if len(pts) < 2:
                continue
            line = _simplify([[float(x), float(y)] for x, y in pts], 0.0005)
            feats.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[round(x, 5), round(y, 5)] for x, y in line],
                    },
                    "properties": {
                        "id": rec["id"],
                        "to": rec.get("downstream_id"),
                        "size_class": rec.get("size_class"),
                    },
                }
            )
        return {
            "type": "FeatureCollection",
            "topology_source": self.registry.raw["topology_source"],
            "features": feats,
        }

    def scenarios_list(self) -> list[dict[str, Any]]:
        out = [
            {
                "key": k,
                "title_en": m["title_en"],
                "summary_en": m["summary_en"],
                "regime": m["regime"],
                "start": m["start"],
                "hours": m["hours"],
            }
            for k, m in SCENARIO_META.items()
        ]
        live = self._live
        if live is not None:
            sc = live["scenario"]
            out.append(
                {
                    "key": "live",
                    "title_en": sc.title_en,
                    "summary_en": sc.summary_en,
                    "regime": sc.regime,
                    "start": sc.start_iso,
                    "hours": sc.hours,
                    "live": live["info"],
                }
            )
        return out

    def scenario_payload(self, key: str) -> dict[str, Any]:
        sc = self.scenario(key)
        res = self.result(key)
        step = res["step_hours"]
        rain = [round(sum(sc.basin_rain_mm_hr[i : i + step]), 1) for i in range(0, sc.hours, step)]
        return {
            "key": key,
            "title_en": sc.title_en,
            "summary_en": sc.summary_en,
            "regime": sc.regime,
            "start": sc.start_iso,
            "hours": sc.hours,
            "step_hours": step,
            "time": sc.time_iso[::step],
            "basin_rain_mm": rain,
            "initial_sources": {
                s: sum(1 for v in sc.initial_source.values() if v == s)
                for s in set(sc.initial_source.values())
            },
            "spinup": sc.spinup,
            "live": self.live_info if key == "live" else None,
            "metrics": res["metrics"],
            "timing": res.get("timing", []),
            "cascade_plans": res["cascade_plans"],
            "tanks": res["tanks"],
        }

    def tank_payload(self, tid: str, key: str | None = None) -> dict[str, Any]:
        rec = self.registry.records.get(tid)
        if rec is None:
            raise KeyError(f"No tank with id '{tid}'")
        out: dict[str, Any] = {k: v for k, v in rec.items() if k != "flow_path"}
        out["flow_path"] = rec.get("flow_path", [])
        sat = self.registry.satellite or {}
        out["satellite"] = {
            "s2_monthly": sat.get("s2_monthly", {}).get(tid, []),
            "s1_ditwah": sat.get("s1_ditwah", {}).get(tid, []),
            "s1_yala": sat.get("s1_yala", {}).get(tid, []),
            # passes from the dataset, plus any fetched from Earth Engine while the server runs
            "s1_recent": sat.get("s1_recent", {}).get(tid, []) + sat.get("s1_live", {}).get(tid, []),
        }
        if key:
            res = self.result(key)
            sc = self.scenario(key)
            out["scenario"] = {
                "key": key,
                **res["tanks"][tid],
                "initial_observed_utc": sc.initial_observed.get(tid),
            }
            cid = rec["cascade_id"]
            plan = res["cascade_plans"].get(cid, {})
            out["cascade_plan"] = {
                "cascade_id": cid,
                "solver_status": plan.get("solver_status"),
                "note": plan.get("note"),
                "action": next((a for a in plan.get("actions", []) if a["tank_id"] == tid), None),
                "crew": [c for c in plan.get("crew_dispatches", []) if c["tank_id"] == tid],
            }
        return out
