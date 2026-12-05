"""Basin planning: forecast-triggered flood plans and drought allocation for every cascade.

Flood (Cyclone Ditwah): decisions use the forecast that existed at the time (Open-Meteo archived
forecasts issued two days ahead). When that forecast shows heavy rain, gated tanks are opened at the
CP-SAT-recommended notch until the storm passes; small ungated tanks cannot drain a cyclone (Ponrajah
1984), so their villages get early warnings instead. Drought (Yala 2026): an uncoordinated baseline in
which every farmer organisation irrigates its whole command is compared with the CP-SAT Bethma plan.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from typing import Any

from ellanga_contracts.models import CascadeOptimizationResult, TankId
from ellanga_hydrology import (
    classify_risk_level,
    classify_seepage_severity,
    storage_to_area_ha,
    storage_to_level_m,
)
from ellanga_hydrology.basin import (
    BasinRegistry,
    BasinScenario,
    irrigation_demand_m3s,
    peak_24h,
    simulate,
)
from ellanga_hydrology.thirappane import orifice_discharge_m3s
from ellanga_optimizer import CascadeOptimizer, compute_gini
from ellanga_optimizer.solver import (
    OFC_GROSS_CONSOL_M3_PER_HA,
    PADDY_GROSS_CONSOL_M3_PER_HA,
    PADDY_GROSS_UNCOORD_M3_PER_HA,
    PADDY_NET_IRRIGATION_M3_PER_HA,
    YALA_IRRIGATION_DAYS,
)

PLANNER_VERSION = "2.3.0"
HEAVY_RAIN_24H_MM = 80.0
RISK_CODE = {"nominal": 0, "watch": 1, "warning": 2, "critical": 3}
FLOOD_CRITICAL_FREEBOARD_M = 0.25
FLOOD_WARNING_FREEBOARD_M = 0.50
TIMING_LEADS_H = (0, 24, 48, 72)


def _forward_24h(series: Sequence[float], i: int) -> float:
    return float(sum(series[i : i + 24]))


def heavy_rain_window(basin_rain: Sequence[float]) -> tuple[int | None, int | None]:
    hits = [i for i in range(len(basin_rain)) if _forward_24h(basin_rain, i) >= HEAVY_RAIN_24H_MM]
    return (hits[0], hits[-1] + 24) if hits else (None, None)


def forecast_series(
    registry: BasinRegistry, scenario: BasinScenario, lead_day: int = 2
) -> list[float] | None:
    """Basin-mean rainfall as forecast `lead_day` days earlier, aligned to the scenario hours."""
    if scenario.key != "ditwah_2025":
        return None
    fc = registry.weather.get("ditwah_forecast")
    if fc is None:
        return None
    times = fc["time"]
    if scenario.start_iso not in times:
        return None
    i0 = times.index(scenario.start_iso)
    key = f"precipitation_previous_day{lead_day}"
    pts = fc["points"]
    out = []
    for h in range(scenario.hours):
        vals = [p[key][i0 + h] for p in pts if i0 + h < len(p[key])]
        out.append(sum(vals) / len(vals) if vals else 0.0)
    return out


def forecast_trigger_hour(forecast: Sequence[float]) -> int | None:
    """Hour to open the gates: 24 h before the first 24-hour window of heavy rain in the forecast.

    Equivalent to the first hour T whose 2-day-ahead forecast shows heavy rain in T+24..T+48, except that
    heavy rain starting within the next day (a storm already arriving) triggers at once (hour 0) instead of
    being skipped in favour of a later storm.
    """
    for t0 in range(max(0, len(forecast) - 23)):
        if sum(forecast[t0 : t0 + 24]) >= HEAVY_RAIN_24H_MM:
            return max(0, t0 - 24)
    return None


def risk_codes(
    registry: BasinRegistry,
    tid: TankId,
    storages: Sequence[float],
    spills: Sequence[float],
    regime: str,
    rho: float = 0.12,
) -> list[int]:
    """Map-facing risk per step.

    Floods: spilling over the spillway is normal operation for a full tank, so it only counts as "watch";
    danger is water approaching the bund top (freeboard) or serious seepage. Droughts use the engine's
    dead-storage and low-storage thresholds.
    """
    spec = registry.specs[tid]
    out = []
    for v, q in zip(storages, spills, strict=False):
        level = storage_to_level_m(spec, v)
        fb = spec.bund_crest_m - level
        sev = classify_seepage_severity(spec, level, rho)
        if regime == "maha_cyclone":
            if fb <= FLOOD_CRITICAL_FREEBOARD_M or sev == "critical":
                code = 3
            elif fb <= FLOOD_WARNING_FREEBOARD_M or sev == "elevated":
                code = 2
            elif q > 0.01 or v >= 0.97 * spec.capacity_m3 or sev == "watch":
                code = 1
            else:
                code = 0
        else:
            code = RISK_CODE[classify_risk_level(spec, v, level, fb, q, rho, sev, None, regime)]  # type: ignore[arg-type]
        out.append(code)
    return out


def _cascade_groups(registry: BasinRegistry) -> list[list[TankId]]:
    return [c["tank_ids"] for c in registry.cascades]


def optimize_cascades(
    registry: BasinRegistry,
    scenario: BasinScenario,
    forecast_peak_24h: Mapping[TankId, float],
    regime: str,
    season_losses_m3: Mapping[TankId, float] | None = None,
) -> dict[str, dict[str, Any]]:
    opt = CascadeOptimizer(time_limit_s=1.0)
    plans: dict[str, dict[str, Any]] = {}
    for cascade in registry.cascades:
        ids = cascade["tank_ids"]
        specs = {}
        for tid in ids:
            s = registry.specs[tid]
            specs[tid] = s.model_copy(
                update={
                    "downstream_id": s.downstream_id if s.downstream_id in ids else None,
                    "upstream_ids": [u for u in s.upstream_ids if u in ids],
                }
            )
        has_gate = any(s.has_gated_spillway for s in specs.values())
        if len(ids) == 1 and not has_gate:
            tid = ids[0]
            plans[cascade["id"]] = {
                "solver_status": "NOT_NEEDED",
                "solve_ms": 0.0,
                "actions": [
                    {
                        "tank_id": tid,
                        "recommended_notch": 0,
                        "max_notches": specs[tid].sluice_notches,
                        "advisory_mode": "spill_warning_only"
                        if regime == "maha_cyclone"
                        else "yala_bethma_allocation",
                        "yala_bethma_fraction": 1.0,
                        "ofc_switch_ha": 0.0,
                        "explanation_en": (
                            "Single small tank with an ungated spillway: "
                            "no coordination lever; warn the village."
                            if regime == "maha_cyclone"
                            else "Single tank: its own stored water sets the share it can cultivate."
                        ),
                    }
                ],
                "crew_dispatches": [],
            }
            continue
        states = {tid: scenario.initial_states[tid] for tid in ids}
        rain = max(forecast_peak_24h.get(tid, 0.0) for tid in ids)
        t0 = time.perf_counter()
        kwargs: dict[str, Any] = {
            "specs": specs,
            "states": states,
            "forecast_rain_24h_mm": rain,
            "regime": regime,
            "available_crews": 2,
            "season_losses_m3": {tid: (season_losses_m3 or {}).get(tid, 0.0) for tid in ids},
            # The basin simulation routes spill and return flow between tanks but not channel transfers,
            # so the plan only counts water that the simulation will actually deliver.
            "allow_transfers": False,
        }
        res: CascadeOptimizationResult = opt.optimize_cascade(**kwargs)
        if res.solver_status == "UNKNOWN":  # out of time before any plan: once more with a larger budget
            res = CascadeOptimizer(time_limit_s=4.0).optimize_cascade(**kwargs)
        actions = [a.model_dump() for a in res.actions]
        note = None
        if res.solver_status in ("UNKNOWN", "MODEL_INVALID"):
            # No plan found (not a proof that the storm is too big): change nothing, warn the villages
            note = "No plan was found in time: gates stay as they are; warn the villages below these tanks."
            for a in actions:
                a.update(
                    {"recommended_notch": 0, "advisory_mode": "spill_warning_only", "explanation_en": note}
                )
        elif res.solver_status not in ("OPTIMAL", "FEASIBLE"):
            # Physical limits exceeded (storm larger than any feasible schedule): release as much as the
            # gates physically allow and rely on warnings for ungated tanks.
            note = (
                "Storm exceeds what any feasible schedule can absorb: "
                "maximum pre-release on gated tanks, warnings elsewhere."
            )
            for a in actions:
                s = specs[a["tank_id"]]
                if s.has_gated_spillway and regime == "maha_cyclone":
                    a.update(
                        {
                            "recommended_notch": s.sluice_notches,
                            "advisory_mode": "sluice_pre_release",
                            "target_release_m3s": s.sluice_q_max_m3s,
                            "explanation_en": note,
                        }
                    )
                elif regime == "maha_cyclone":
                    a.update(
                        {
                            "recommended_notch": 0,
                            "advisory_mode": "spill_warning_only",
                            "explanation_en": note,
                        }
                    )
        plans[cascade["id"]] = {
            "solver_status": res.solver_status,
            "note": note,
            "solve_ms": round(res.solve_ms, 1),
            "wall_ms": round((time.perf_counter() - t0) * 1000, 1),
            "forecast_peak_24h_mm": round(rain, 1),
            "actions": actions,
            "crew_dispatches": [c.model_dump() for c in res.crew_dispatches],
            "yala_equity_gini_before": res.yala_equity_gini_before,
            "yala_equity_gini_after": res.yala_equity_gini_after,
        }
    return plans


def _with_initial(scenario: BasinScenario, res: Any, tid: TankId) -> tuple[list[float], list[float]]:
    """Storage and spill series with the starting state prepended (length = hours + 1)."""
    storage = [scenario.initial_states[tid].storage_m3, *res.storage_series_m3[tid]]
    return storage, [0.0, *res.spill_series_m3s[tid]]


def _downsample(series: Sequence[float], every: int) -> list[float]:
    return [round(float(v), 4) for v in series[::every]]


def quiet_plans(registry: BasinRegistry) -> dict[str, dict[str, Any]]:
    """Cascade plans for a day with no heavy rain ahead: no gate action, keep watching (no optimiser run)."""
    note = "No heavy rain in the forecast: no gate action is needed."
    return {
        c["id"]: {
            "solver_status": "NOT_NEEDED",
            "note": note,
            "solve_ms": 0.0,
            "actions": [
                {
                    "tank_id": tid,
                    "recommended_notch": 0,
                    "max_notches": registry.specs[tid].sluice_notches,
                    "advisory_mode": "monitor",
                    "explanation_en": "No heavy rain in the forecast: usual operation, keep watching.",
                }
                for tid in c["tank_ids"]
            ],
            "crew_dispatches": [],
        }
        for c in registry.cascades
    }


def flood_plan(
    registry: BasinRegistry,
    scenario: BasinScenario,
    step: int = 3,
    forecast: Sequence[float] | None = None,
    forecast_source: str | None = None,
) -> dict[str, Any]:
    """Flood plan for a scenario. `forecast` (basin-mean mm per hour) overrides the archived forecast; Live
    mode passes today's forecast, which is also the scenario's rain, and names where it came from."""
    hours = scenario.hours
    heavy_start, heavy_end = heavy_rain_window(scenario.basin_rain_mm_hr)
    fc = list(forecast) if forecast is not None else forecast_series(registry, scenario)
    trigger = forecast_trigger_hour(fc) if fc else None
    if trigger is None and heavy_start is not None:
        trigger = max(0, heavy_start - 48)
    close = min(hours, (heavy_end or hours) + 12)

    # What the planners expected (forecast) at each tank's weather point, for CP-SAT
    fc_peak: dict[TankId, float] = {}
    fcw = registry.weather.get("ditwah_forecast")
    if fcw and scenario.start_iso in fcw["time"]:
        i0 = fcw["time"].index(scenario.start_iso)
        pt_peak = [peak_24h(p["precipitation_previous_day2"][i0 : i0 + hours]) for p in fcw["points"]]
        fc_peak = {tid: pt_peak[registry.records[tid]["weather_point"]] for tid in registry.specs}
    else:
        fc_peak = {tid: peak_24h(scenario.rainfall_mm_hr[tid]) for tid in registry.specs}

    # No heavy rain ahead (Live mode on a quiet day): no gate opens, so there is nothing to optimise
    plans = (
        quiet_plans(registry)
        if trigger is None
        else optimize_cascades(registry, scenario, fc_peak, "maha_cyclone")
    )
    notch_for: dict[TankId, int] = {}
    for p in plans.values():
        for a in p["actions"]:
            notch_for[a["tank_id"]] = (
                int(a["recommended_notch"]) if registry.specs[a["tank_id"]].has_gated_spillway else 0
            )

    def gate_schedule(open_at: int | None, close_at: int) -> dict[TankId, list[int]]:
        sched: dict[TankId, list[int]] = {}
        for tid in registry.order:
            n = notch_for.get(tid, 0)
            if n <= 0 or open_at is None:
                sched[tid] = [0] * hours
            else:
                sched[tid] = [n if open_at <= h < close_at else 0 for h in range(hours)]
        return sched

    t0 = time.perf_counter()
    baseline = simulate(registry, scenario, {tid: 0 for tid in registry.order})
    opened = gate_schedule(trigger, close)
    plan = simulate(registry, scenario, opened) if any(any(v) for v in opened.values()) else baseline
    sim_ms = round((time.perf_counter() - t0) * 1000, 1)

    timing = []
    terminal_ids = [tid for tid in registry.order if registry.specs[tid].downstream_id is None]
    gated_ids = [tid for tid in registry.order if notch_for.get(tid, 0) > 0]
    base_spill_total = sum(baseline.total_spill_volume_m3[t] for t in terminal_ids)
    base_gated_peak = sum(baseline.peak_spill_m3s[t] for t in gated_ids)
    for lead in TIMING_LEADS_H:
        if heavy_start is None:
            break
        open_at = max(0, heavy_start - lead)
        r = simulate(registry, scenario, gate_schedule(open_at, close))
        spill = sum(r.total_spill_volume_m3[t] for t in terminal_ids)
        gated_peak = sum(r.peak_spill_m3s[t] for t in gated_ids)
        timing.append(
            {
                "lead_h": lead,
                "open_at_h": open_at,
                "outflow_m3": round(spill, 0),
                "outflow_avoided_m3": round(base_spill_total - spill, 0),
                "gated_peak_spill_cut_pct": round(100 * (base_gated_peak - gated_peak) / base_gated_peak, 1)
                if base_gated_peak > 0
                else 0.0,
                "overtopped": sum(1 for v in r.min_freeboard_m.values() if v < 0),
            }
        )

    def first_critical(res: Any, tid: TankId) -> int | None:
        codes = risk_codes(
            registry, tid, res.storage_series_m3[tid], res.spill_series_m3s[tid], "maha_cyclone"
        )
        return next((h + 1 for h, c in enumerate(codes) if c >= 3), None)

    terminal = [tid for tid in registry.order if registry.specs[tid].downstream_id is None]
    tanks: dict[TankId, dict[str, Any]] = {}
    for tid in registry.order:
        spec = registry.specs[tid]
        fb_b = baseline.first_spill_hour.get(tid)
        fb_p = plan.first_spill_hour.get(tid)
        fc_b = first_critical(baseline, tid)
        fc_p = first_critical(plan, tid)
        s_b, q_b = _with_initial(scenario, baseline, tid)
        s_p, q_p = _with_initial(scenario, plan, tid)
        tanks[tid] = {
            "fill_base": _downsample([100 * v / spec.capacity_m3 for v in s_b], step),
            "fill_plan": _downsample([100 * v / spec.capacity_m3 for v in s_p], step),
            "spill_base": _downsample(q_b, step),
            "spill_plan": _downsample(q_p, step),
            "risk_base": risk_codes(registry, tid, s_b[::step], q_b[::step], "maha_cyclone"),
            "risk_plan": risk_codes(registry, tid, s_p[::step], q_p[::step], "maha_cyclone"),
            "notch_plan": notch_for.get(tid, 0),
            "first_spill_h_base": fb_b,
            "first_spill_h_plan": fb_p,
            "first_critical_h_base": fc_b,
            "first_critical_h_plan": fc_p,
            "warning_lead_h": (fc_p - trigger) if (fc_p is not None and trigger is not None) else None,
            "min_freeboard_base_m": baseline.min_freeboard_m[tid],
            "min_freeboard_plan_m": plan.min_freeboard_m[tid],
            "spill_volume_base_m3": baseline.total_spill_volume_m3[tid],
            "spill_volume_plan_m3": plan.total_spill_volume_m3[tid],
            "initial_source": scenario.initial_source[tid],
        }
    leads = sorted(
        v["warning_lead_h"]
        for v in tanks.values()
        if v["warning_lead_h"] is not None and v["warning_lead_h"] >= 0
    )
    exposed = [tid for tid, v in tanks.items() if v["min_freeboard_base_m"] < 0.25]
    metrics = {
        "trigger_h": trigger,
        "trigger_source": (
            f"today's forecast ({forecast_source or 'live weather forecast'})"
            if forecast is not None
            else "archived 2-day-ahead forecast (Open-Meteo Previous Runs)"
            if fc
            else "assumed 48 h before heavy rain"
        ),
        "heavy_rain_start_h": heavy_start,
        "heavy_rain_end_h": heavy_end,
        "gates_close_h": close,
        "basin_peak_24h_mm": peak_24h(scenario.basin_rain_mm_hr),
        "forecast_peak_24h_mm_median": round(sorted(fc_peak.values())[len(fc_peak) // 2], 1)
        if fc_peak
        else None,
        "tanks": len(registry.order),
        "tanks_spilling_base": sum(1 for v in tanks.values() if v["first_spill_h_base"] is not None),
        "tanks_overtopping_base": sum(1 for v in tanks.values() if v["min_freeboard_base_m"] < 0),
        "tanks_overtopping_plan": sum(1 for v in tanks.values() if v["min_freeboard_plan_m"] < 0),
        "tanks_near_crest_base": len(exposed),
        "buildings_exposed_base": sum(registry.specs[t].downstream_households for t in exposed),
        "outflow_volume_base_m3": round(sum(baseline.total_spill_volume_m3[t] for t in terminal), 0),
        "outflow_volume_plan_m3": round(sum(plan.total_spill_volume_m3[t] for t in terminal), 0),
        "tanks_reaching_critical_base": sum(
            1 for v in tanks.values() if v["first_critical_h_base"] is not None
        ),
        "tanks_reaching_critical_plan": sum(
            1 for v in tanks.values() if v["first_critical_h_plan"] is not None
        ),
        "gated_tanks_opened": sum(1 for n in notch_for.values() if n > 0),
        "warning_lead_h_median": leads[len(leads) // 2] if leads else None,
        "warning_lead_h_min": leads[0] if leads else None,
        "tanks_warned_after_trigger": len(leads),
        "tanks_critical_before_trigger": sum(
            1 for v in tanks.values() if v["warning_lead_h"] is not None and v["warning_lead_h"] < 0
        ),
        "mass_balance_error_m3": baseline.cascade_mass_balance_error_m3,
        "simulation_ms": sim_ms,
    }
    return {
        "kind": "flood",
        "step_hours": step,
        "tanks": tanks,
        "cascade_plans": plans,
        "timing": timing,
        "metrics": metrics,
    }


# Gross sluice releases (field need + canal losses) from the optimizer's IWMI/DoA agronomy, as mm/day of
# cultivated area over the Yala irrigation season: 1 mm over 1 ha = 10 m3.
UNCOORD_PADDY_MM_DAY = PADDY_GROSS_UNCOORD_M3_PER_HA / YALA_IRRIGATION_DAYS / 10.0
CONSOL_PADDY_MM_DAY = PADDY_GROSS_CONSOL_M3_PER_HA / YALA_IRRIGATION_DAYS / 10.0
CONSOL_OFC_MM_DAY = OFC_GROSS_CONSOL_M3_PER_HA / YALA_IRRIGATION_DAYS / 10.0
PADDY_MM_DAY = CONSOL_PADDY_MM_DAY


def rotation_schedule(spec: Any, target_m3s: float, hours: int, start_hour: int = 6) -> list[int]:
    """Daily irrigation turns: open at the smallest notch that meets the target for k hours each day."""
    if target_m3s <= 0.0:
        return [0] * hours
    q_notch = spec.sluice_q_max_m3s / spec.sluice_notches
    n_open = max(1, min(spec.sluice_notches, math.ceil(target_m3s / q_notch)))
    duty = min(24, max(1, round(24.0 * target_m3s / (n_open * q_notch))))
    return [n_open if ((h - start_hour) % 24) < duty else 0 for h in range(hours)]


def adaptive_schedule(
    spec: Any, target_m3s: float, storages: Sequence[float], hours: int, start_hour: int = 6
) -> list[int]:
    """Daily irrigation turns sized for each day's water level, so delivery tracks the target.

    The sluice passes less water as the level falls, so each day uses the level from the previous
    simulation pass to pick the smallest notch that can meet the day's volume, and the number of open
    hours. Rounding carries over both ways (a shortfall is added to the next day, a surplus taken off it),
    so small tanks are neither over- nor under-served over the season.
    """
    sched = [0] * hours
    if target_m3s <= 0.0:
        return sched
    owed = 0.0
    for day in range(math.ceil(hours / 24)):
        h0 = day * 24
        owed += target_m3s * 86_400.0
        if owed <= 0.0:  # yesterday's rounding already delivered today's share
            continue
        v = storages[min(h0, len(storages) - 1)]
        if v <= spec.dead_storage_m3 * 1.01:
            owed = 0.0  # nothing above the sill; the shortfall is real, not carried
            continue
        level = storage_to_level_m(spec, v)
        notch, q = spec.sluice_notches, 0.0
        for n in range(1, spec.sluice_notches + 1):
            q = orifice_discharge_m3s(spec, level, n)
            if q * 86_400.0 >= owed:
                notch = n
                break
        if q <= 0.0:
            continue
        open_h = max(0, min(24, round(owed / (q * 3600.0))))
        owed -= open_h * q * 3600.0  # a surplus from rounding up is owed back the next day
        for h in range(h0, min(h0 + 24, hours)):
            if ((h - start_hour) % 24) < open_h:
                sched[h] = notch
    return sched


# FAO Irrigation & Drainage Paper 33 seasonal yield-response factors (Ky): 1 - Ya/Ym = Ky (1 - ETa/ETm)
KY_PADDY = 1.10
KY_OFC = 0.90


def relative_yield(satisfaction: float, paddy_share: float) -> float:
    ky = paddy_share * KY_PADDY + (1.0 - paddy_share) * KY_OFC
    return max(0.0, 1.0 - ky * (1.0 - min(1.0, satisfaction)))


def season_losses_m3(registry: BasinRegistry, scenario: BasinScenario, tid: TankId) -> float:
    """Evaporation (net of rain on the water) and seepage a tank loses over the scenario, in m3."""
    spec = registry.specs[tid]
    st = scenario.initial_states[tid]
    days = scenario.hours / 24.0
    area_m2 = storage_to_area_ha(spec, st.storage_m3) * 10_000.0
    net_evap_m = max(0.0, (sum(scenario.et0_mm_hr[tid]) * 1.05 - sum(scenario.rainfall_mm_hr[tid])) / 1000.0)
    return 0.8 * area_m2 * net_evap_m + 0.5 * area_m2 * 0.004 * days


def budget_fraction(
    registry: BasinRegistry, scenario: BasinScenario, tid: TankId, mm_day: float | None = None
) -> float:
    """Share of the command area the stored water can carry through the season at `mm_day` (no transfers)."""
    spec = registry.specs[tid]
    st = scenario.initial_states[tid]
    days = scenario.hours / 24.0
    usable = max(0.0, st.storage_m3 - spec.dead_storage_m3 - season_losses_m3(registry, scenario, tid))
    demand = spec.command_ha * 10_000.0 * (mm_day or PADDY_MM_DAY) / 1000.0 * days
    return max(0.0, min(1.0, usable / demand)) if demand > 0 else 0.0


MIN_BLOCK_HA = 0.5  # a farmer society does not cultivate a Bethma block smaller than half a hectare


def drought_plan(registry: BasinRegistry, scenario: BasinScenario, step: int = 24) -> dict[str, Any]:
    hours = scenario.hours
    losses = {tid: season_losses_m3(registry, scenario, tid) for tid in registry.specs}
    no_rain = {tid: 0.0 for tid in registry.specs}
    plans = optimize_cascades(registry, scenario, no_rain, "yala_drought", losses)
    frac: dict[TankId, float] = {}
    ofc: dict[TankId, float] = {}
    source: dict[TankId, str] = {}
    for p in plans.values():
        solved = p["solver_status"] in ("OPTIMAL", "FEASIBLE")
        for a in p["actions"]:
            tid = a["tank_id"]
            if solved:
                frac[tid], ofc[tid], source[tid] = (
                    float(a.get("yala_bethma_fraction", 1.0)),
                    float(a.get("ofc_switch_ha", 0.0)),
                    "cp-sat",
                )
            else:
                frac[tid], ofc[tid], source[tid] = (
                    budget_fraction(registry, scenario, tid),
                    0.0,
                    "water-budget",
                )

    for tid in list(frac):
        if frac[tid] * registry.specs[tid].command_ha < MIN_BLOCK_HA:
            frac[tid], ofc[tid] = 0.0, 0.0
    # Every consumer (tank drawer, copilot tools) reads the final allocation from the cascade plans too
    for p in plans.values():
        for a in p["actions"]:
            if a["tank_id"] in frac:
                a["yala_bethma_fraction"] = round(frac[a["tank_id"]], 3)
                a["ofc_switch_ha"] = round(ofc.get(a["tank_id"], 0.0), 1)
                a["allocation_source"] = source.get(a["tank_id"], "water-budget")

    def target_q(tid: TankId, fraction: float, ofc_ha: float) -> float:
        spec = registry.specs[tid]
        cultivated = fraction * spec.command_ha
        ofc_ha = min(ofc_ha, cultivated)
        mm_day = ((cultivated - ofc_ha) * CONSOL_PADDY_MM_DAY + ofc_ha * CONSOL_OFC_MM_DAY) / max(
            spec.command_ha, 1e-6
        )
        return irrigation_demand_m3s(spec, mm_day)

    def naive_fraction(tid: TankId) -> float:
        """Uncoordinated baseline: each society plants what its own tank seems to support on a naive net
        budget (ignores canal losses and evaporation), then irrigates scattered fields."""
        spec = registry.specs[tid]
        usable = max(0.0, scenario.initial_states[tid].storage_m3 - spec.dead_storage_m3)
        return max(0.0, min(1.0, usable / (spec.command_ha * PADDY_NET_IRRIGATION_M3_PER_HA)))

    # Baseline: the usual Kanna-meeting decision without cascade coordination. Each society plants paddy on
    # the share its own tank can carry at the standard duty for scattered fields (canal losses and evaporation
    # counted), with no Bethma consolidation, no crop switch and no transfers. The naive variant (plant what
    # the tank appears to hold, ignoring losses) is reported alongside as the no-planning case.
    base_frac = {
        tid: budget_fraction(registry, scenario, tid, UNCOORD_PADDY_MM_DAY) for tid in registry.order
    }
    naive_frac = {tid: naive_fraction(tid) for tid in registry.order}

    def base_q(tid: TankId) -> float:
        return irrigation_demand_m3s(registry.specs[tid], UNCOORD_PADDY_MM_DAY * base_frac[tid])

    def naive_q(tid: TankId) -> float:
        return irrigation_demand_m3s(registry.specs[tid], UNCOORD_PADDY_MM_DAY * naive_frac[tid])

    def plan_q(tid: TankId) -> float:
        return target_q(tid, frac.get(tid, 1.0), ofc.get(tid, 0.0))

    # Both sides irrigate to their own demand and adjust turns as the level falls (two correction passes);
    # the baseline differs only in what it plants and how it conveys water, never in a worse rota.
    def run(q_fn: Any) -> Any:
        sched = {tid: rotation_schedule(registry.specs[tid], q_fn(tid), hours) for tid in registry.order}
        res = simulate(registry, scenario, sched)
        for _ in range(2):
            sched = {
                tid: adaptive_schedule(registry.specs[tid], q_fn(tid), res.storage_series_m3[tid], hours)
                for tid in registry.order
            }
            res = simulate(registry, scenario, sched)
        return res

    t0 = time.perf_counter()
    baseline, plan, naive = run(base_q), run(plan_q), run(naive_q)
    sim_ms = round((time.perf_counter() - t0) * 1000, 1)

    season_days = hours / 24.0

    def stats(res: Any, tid: TankId, planted_ha: float, mm_day: float, paddy_share: float) -> dict[str, Any]:
        spec = registry.specs[tid]
        delivered = res.total_sluice_release_m3[tid]
        demand = planted_ha * 10.0 * mm_day * season_days
        series = res.storage_series_m3[tid]
        dead_steps = sum(1 for v in series if v <= spec.dead_storage_m3 * 1.01)
        first_dead = next((h + 1 for h, v in enumerate(series) if v <= spec.dead_storage_m3 * 1.01), None)
        dead_day = round(first_dead / 24.0, 1) if first_dead else None
        # A crop fails if its tank runs dry before the last few days; otherwise yield follows the water it got
        # (FAO-33 yield response). Harvest is reported as full-yield-equivalent hectares.
        satisfaction = delivered / demand if demand else 1.0
        survives = dead_day is None or dead_day >= season_days - 3
        harvested = planted_ha * relative_yield(satisfaction, paddy_share) if survives else 0.0
        return {
            "delivered_m3": round(delivered, 0),
            "demand_m3": round(demand, 0),
            "satisfaction": round(satisfaction, 3),
            "days_at_dead_storage": round(dead_steps / 24.0, 1),
            "dead_storage_day": dead_day,
            "planted_ha": round(planted_ha, 1),
            "harvested_ha": round(harvested, 1),
            "lost_ha": round(planted_ha - harvested, 1),
        }

    tanks: dict[TankId, dict[str, Any]] = {}
    for tid in registry.order:
        spec = registry.specs[tid]
        planted_plan = frac.get(tid, 1.0) * spec.command_ha
        plan_mm = (
            target_q(tid, frac.get(tid, 1.0), ofc.get(tid, 0.0))
            * 86_400.0
            * 1000.0
            / max(planted_plan * 10_000.0, 1e-6)
        )
        paddy_share_plan = (
            max(0.0, planted_plan - min(ofc.get(tid, 0.0), planted_plan)) / planted_plan
            if planted_plan
            else 1.0
        )
        sb = stats(baseline, tid, base_frac[tid] * spec.command_ha, UNCOORD_PADDY_MM_DAY, 1.0)
        sp = stats(plan, tid, planted_plan, plan_mm, paddy_share_plan)
        s_b, q_b = _with_initial(scenario, baseline, tid)
        s_p, q_p = _with_initial(scenario, plan, tid)
        tanks[tid] = {
            "fill_base": _downsample([100 * v / spec.capacity_m3 for v in s_b], step),
            "fill_plan": _downsample([100 * v / spec.capacity_m3 for v in s_p], step),
            "risk_base": risk_codes(registry, tid, s_b[::step], q_b[::step], "yala_drought"),
            "risk_plan": risk_codes(registry, tid, s_p[::step], q_p[::step], "yala_drought"),
            "bethma_fraction": round(frac.get(tid, 1.0), 3),
            "ofc_ha": round(ofc.get(tid, 0.0), 1),
            "baseline_fraction": round(base_frac[tid], 3),
            "allocation_source": source.get(tid, "water-budget"),
            "base": sb,
            "plan": sp,
            "initial_source": scenario.initial_source[tid],
        }
    naive_stats = {
        tid: stats(naive, tid, naive_frac[tid] * registry.specs[tid].command_ha, UNCOORD_PADDY_MM_DAY, 1.0)
        for tid in registry.order
    }
    sat_b = [v["base"]["satisfaction"] for v in tanks.values()]
    sat_p = [v["plan"]["satisfaction"] for v in tanks.values()]
    dead_b = sorted(
        v["base"]["dead_storage_day"] for v in tanks.values() if v["base"]["dead_storage_day"] is not None
    )
    metrics = {
        "tanks": len(registry.order),
        "season_days": round(hours / 24.0, 0),
        "planted_ha_base": round(sum(v["base"]["planted_ha"] for v in tanks.values()), 0),
        "harvested_ha_base": round(sum(v["base"]["harvested_ha"] for v in tanks.values()), 0),
        "lost_ha_base": round(sum(v["base"]["lost_ha"] for v in tanks.values()), 0),
        "planted_ha_plan": round(sum(v["plan"]["planted_ha"] for v in tanks.values()), 0),
        "harvested_ha_plan": round(sum(v["plan"]["harvested_ha"] for v in tanks.values()), 0),
        "lost_ha_plan": round(sum(v["plan"]["lost_ha"] for v in tanks.values()), 0),
        "planted_ha_naive": round(sum(naive_stats[t]["planted_ha"] for t in registry.order), 0),
        "harvested_ha_naive": round(sum(naive_stats[t]["harvested_ha"] for t in registry.order), 0),
        "tanks_reaching_dead_storage_naive": sum(
            1 for t in registry.order if naive_stats[t]["days_at_dead_storage"] > 0
        ),
        "ofc_ha_plan": round(sum(min(v["ofc_ha"], v["plan"]["planted_ha"]) for v in tanks.values()), 0),
        "harvest_basis": "full-yield-equivalent hectares: FAO-33 yield response to the water delivered",
        "demand_m3": round(sum(v["base"]["demand_m3"] for v in tanks.values()), 0),
        "delivered_base_m3": round(sum(v["base"]["delivered_m3"] for v in tanks.values()), 0),
        "delivered_plan_m3": round(sum(v["plan"]["delivered_m3"] for v in tanks.values()), 0),
        "cultivated_share_plan": round(
            sum(frac.get(t, 1.0) * registry.specs[t].command_ha for t in registry.order)
            / sum(registry.specs[t].command_ha for t in registry.order),
            3,
        ),
        "tanks_reaching_dead_storage_base": sum(
            1 for v in tanks.values() if v["base"]["days_at_dead_storage"] > 0
        ),
        "tanks_reaching_dead_storage_plan": sum(
            1 for v in tanks.values() if v["plan"]["days_at_dead_storage"] > 0
        ),
        "median_dead_storage_day_base": dead_b[len(dead_b) // 2] if dead_b else None,
        "dead_storage_tank_days_base": round(
            sum(v["base"]["days_at_dead_storage"] for v in tanks.values()), 0
        ),
        "dead_storage_tank_days_plan": round(
            sum(v["plan"]["days_at_dead_storage"] for v in tanks.values()), 0
        ),
        "end_storage_base_m3": round(sum(baseline.final_states[t].storage_m3 for t in registry.order), 0),
        "end_storage_plan_m3": round(sum(plan.final_states[t].storage_m3 for t in registry.order), 0),
        "satisfaction_gini_base": compute_gini(sat_b),
        "satisfaction_gini_plan": compute_gini(sat_p),
        "allocation_sources": {s: sum(1 for v in source.values() if v == s) for s in set(source.values())},
        "mass_balance_error_m3": baseline.cascade_mass_balance_error_m3,
        "simulation_ms": sim_ms,
    }
    return {"kind": "drought", "step_hours": step, "tanks": tanks, "cascade_plans": plans, "metrics": metrics}
