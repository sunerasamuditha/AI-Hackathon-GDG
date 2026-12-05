"""Basin tools shared by the ADK copilot agent and the public MCP server.

Each tool returns compact, factual JSON with units, so an agent can answer questions about real tanks
without inventing numbers. Values marked "estimated" come from size-based rules, not measurements.

`scenario` is "ditwah_2025" (Cyclone Ditwah replay), "yala_2026" (Yala drought replay) or "live" (today's
estimated levels and the next 10 days of the forecast; hour 0 is now).
"""

from __future__ import annotations

import functools
from typing import Any

from ellanga_api.basin.service import BasinService

_basin: BasinService | None = None
_forecast_fn: Any = None

SCENARIOS = ("ditwah_2025", "yala_2026")


def bind(basin: BasinService, forecast_fn: Any = None) -> None:
    global _basin, _forecast_fn
    _basin, _forecast_fn = basin, forecast_fn


def _svc() -> BasinService:
    if _basin is None:
        raise RuntimeError("Basin tools are not bound to a BasinService")
    return _basin


class LiveNotReady(Exception):
    """Live mode was asked for before its first build: say so instead of answering from a replay."""


def _scenario(name: str) -> str:
    """A scenario the tools can read: the two replays, or Live mode once it is ready."""
    if name == "live":
        if _basin is not None and _basin.live_info is not None:
            return "live"
        raise LiveNotReady(BasinService.LIVE_NOT_READY)
    return name if name in SCENARIOS else "ditwah_2025"


def _live_guard(fn: Any) -> Any:
    """Tools answer {"available": False, "reason": ...} when Live mode is asked for before it is ready, so the
    agent never presents the 2025 cyclone replay as today's state."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except LiveNotReady as exc:
            return {"available": False, "reason": str(exc)}

    return wrapper


def _names() -> dict[str, str]:
    return {t["id"]: t["name_en"] for t in _svc().registry.raw["tanks"]}


def _cascade_names() -> dict[str, str]:
    return {c["id"]: c["name_en"] for c in _svc().registry.cascades}


def find_tank(name: str) -> dict[str, Any]:
    """Find tanks by name or nearby village (English, Sinhala or Tamil). Returns up to 5 matches with ids."""
    needle = name.strip().lower()
    hits = []
    for t in _svc().registry.raw["tanks"]:
        names = [t.get("name_en"), t.get("name_si"), t.get("name_ta"), t.get("nearest_place")]
        if any(needle and n and needle in n.lower() for n in names):
            hits.append(
                {
                    "id": t["id"],
                    "name": t["name_en"],
                    "name_si": t.get("name_si"),
                    "name_ta": t.get("name_ta"),
                    "area_ha": t["area_ha"],
                    "size": t["size_class"],
                    "nearest_village": t.get("nearest_place"),
                    "cascade": _cascade_names().get(t.get("cascade_id", ""), None),
                    "cascade_id": t.get("cascade_id"),
                }
            )
    hits.sort(key=lambda h: -h["area_ha"])
    return {"query": name, "matches": hits[:5], "count": len(hits)}


@_live_guard
def tank_status(tank_id: str, scenario: str = "ditwah_2025") -> dict[str, Any]:
    """Facts and scenario outcome for one tank: size, flows, danger timing or harvest, plan action."""
    svc = _svc()
    key = _scenario(scenario)
    d = svc.tank_payload(tank_id, key)
    sc = d.get("scenario", {})
    out: dict[str, Any] = {
        "id": tank_id,
        "name": d["name_en"],
        "size": d["size_class"],
        "water_area_ha": d["area_ha"],
        "estimated_capacity_m3": d["params"]["capacity_m3"],
        "buildings_downstream": d.get("buildings_downstream"),
        "flows_into": _names().get(
            d.get("downstream_id") or "", "a stream or river (last tank in its cascade)"
        ),
        "fed_by_tanks": [_names()[u] for u in d.get("upstream_ids", [])][:8],
        "cascade": _cascade_names().get(d.get("cascade_id", ""), None),
        "cascade_id": d.get("cascade_id"),
        "scenario": key,
        "plan_action": (d.get("cascade_plan") or {}).get("action"),
    }
    if key == "live" and sc.get("fill_base"):
        series = sc["fill_base"]
        out["fill_now_pct_estimated"] = series[0]
        out["fill_highest_next_10_days_pct"] = max(series)
    if "first_critical_h_base" in sc:
        out.update(
            {
                k: sc.get(k)
                for k in (
                    "first_critical_h_base",
                    "first_critical_h_plan",
                    "warning_lead_h",
                    "min_freeboard_base_m",
                    "min_freeboard_plan_m",
                    "notch_plan",
                )
            }
        )
    elif "base" in sc:
        out.update(
            {
                "without_coordination": sc["base"],
                "with_plan": sc["plan"],
                "bethma_fraction": sc.get("bethma_fraction"),
            }
        )
    return out


@_live_guard
def tanks_at_risk(scenario: str = "ditwah_2025", limit: int = 5) -> dict[str, Any]:
    """Tanks in most danger (flood: least margin below the bund top; drought: earliest to run dry)."""
    svc = _svc()
    key = _scenario(scenario)
    res = svc.result(key)
    names = {t["id"]: t["name_en"] for t in svc.registry.raw["tanks"]}
    rows = []
    for tid, v in res["tanks"].items():
        if "min_freeboard_base_m" in v:
            rows.append(
                {
                    "id": tid,
                    "name": names[tid],
                    "min_freeboard_m": v["min_freeboard_base_m"],
                    "reaches_critical_hour": v.get("first_critical_h_base"),
                    "warning_lead_h": v.get("warning_lead_h"),
                }
            )
        else:
            rows.append(
                {
                    "id": tid,
                    "name": names[tid],
                    "runs_dry_day": v["base"].get("dead_storage_day"),
                    "crop_lost_ha": v["base"].get("lost_ha"),
                }
            )
    if res["kind"] == "flood":
        rows.sort(key=lambda r: r["min_freeboard_m"])
    else:
        rows.sort(
            key=lambda r: (r["runs_dry_day"] is None, 999 if r["runs_dry_day"] is None else r["runs_dry_day"])
        )
    return {"scenario": key, "tanks": rows[: max(1, min(limit, 15))]}


@_live_guard
def basin_summary(scenario: str = "ditwah_2025") -> dict[str, Any]:
    """Headline numbers for the whole basin (counts, rainfall, warnings, water held back or harvest)."""
    svc = _svc()
    key = _scenario(scenario)
    res = svc.result(key)
    reg = svc.registry.raw
    return {
        "scenario": key,
        "study_area": reg["study_area"],
        "counts": reg["counts"],
        "metrics": res["metrics"],
        "gate_timing": res.get("timing", []),
        "data_notes": {
            "topology": reg["topology_source"],
            "satellite_data": svc.registry.satellite is not None,
        },
        # Live mode: when it was built, the radar pass it starts from and where the forecast came from
        **({"live": svc.live_info} if key == "live" else {}),
    }


@_live_guard
def cascade_info(cascade: str, scenario: str = "ditwah_2025") -> dict[str, Any]:
    """One cascade (id like "c010" or a name): its tanks and the plan's outcome for that cascade only."""
    from ellanga_api.ai.features import cascade_facts

    svc = _svc()
    needle = cascade.strip().lower()
    match = next(
        (c for c in svc.registry.cascades if c["id"] == needle or needle in c["name_en"].lower()), None
    )
    if match is None:
        options = [f"{c['id']}: {c['name_en']} ({c['tank_count']} tanks)" for c in svc.registry.cascades]
        return {"found": False, "query": cascade, "cascades": options}
    facts = cascade_facts(svc, _scenario(scenario), match["id"])
    names = _names()
    return {
        "found": True,
        "id": match["id"],
        "name": match["name_en"],
        "tank_count": match["tank_count"],
        "water_area_ha": match["water_area_ha"],
        "last_tank": names[match["terminal_id"]],
        "plan": facts,
    }


@_live_guard
def gate_timing(scenario: str = "ditwah_2025") -> dict[str, Any]:
    """Flood water gated tanks keep out of the flood when opened 0, 24, 48 or 72 hours before heavy rain."""
    return {"scenario": _scenario(scenario), "options": _svc().result(_scenario(scenario)).get("timing", [])}


def rain_forecast() -> dict[str, Any]:
    """Live 10-day rainfall forecast for the basin (Google Maps Platform Weather API), with 72 h totals."""
    if _forecast_fn is None:
        return {"available": False, "reason": "Live forecast is not configured on this server."}
    try:
        data = _forecast_fn()
    except Exception as exc:  # the forecast is optional context for the agent
        return {"available": False, "reason": f"Weather service unavailable ({type(exc).__name__})"}
    daily = []
    hours = data["points"][1]["hours"] if len(data["points"]) > 1 else data["points"][0]["hours"]
    for d in range(0, min(len(hours), 240), 24):
        chunk = hours[d : d + 24]
        daily.append({"day_start": chunk[0]["time"], "rain_mm": round(sum(h["rain_mm"] for h in chunk), 1)})
    return {
        "available": True,
        "provider": data["provider"],
        "next_72h_mm_west_centre_east": data.get("next_72h_mm"),
        "daily_centre": daily,
    }


TOOLS = [find_tank, tank_status, cascade_info, tanks_at_risk, basin_summary, gate_timing, rain_forecast]
