"""Real wired MCP server (`ellanga-hydrology-mcp`) exposing deterministic hydrology, CP-SAT, and SAR tools.

Uses `mcp>=2.0` (`MCPServer`, the official v2 rename of `FastMCP`, with fallback import for
`mcp<2`). Every ADK agent, FastAPI route, and CI verification test invokes these exact
registered MCP tools through `list_wired_mcp_tools()` and `invoke_mcp_tool()` so zero
tool calls bypass MCP.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
from collections.abc import Coroutine
from pathlib import Path
from typing import Any, cast

from ellanga_contracts.models import (
    RegimeMode,
    SarObservation,
    TankBidProposal,
    TankDynamicState,
    TankId,
)
from ellanga_hydrology import (
    THIRAPPANE_TANKS,
    TOPOLOGICAL_ORDER,
    CascadeHydrologyEngine,
    get_tank_specs_ordered,
    load_scenario,
)
from ellanga_optimizer import CascadeOptimizer

try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # pragma: no cover - compatibility with mcp 1.x
    from mcp.server.fastmcp import FastMCP  # type: ignore[import-not-found,no-redef]

from ellanga_api.config import find_repo_root, get_tracer

_TRACER = get_tracer("ellanga.mcp")

mcp_server = FastMCP(
    "ellanga-hydrology-mcp",
    instructions=(
        "Deterministic IWMI RR-48 Thirappane 6-Tank Cascade hydrology engine, Ponrajah (1984) "
        "small-sluice physics prover, Google OR-Tools CP-SAT cascade optimizer, counterfactual "
        "prover, and Sentinel-1C/1D SAR virtual sensor state store."
    ),
)

_HYDROLOGY_ENGINE = CascadeHydrologyEngine()
_CASCADE_OPTIMIZER = CascadeOptimizer()


def _sar_json_path() -> Path:
    return find_repo_root() / "pipeline" / "geo" / "data" / "thirappane_sar_observations.json"


def _validate_tank_id(tank_id: str) -> TankId:
    if tank_id not in THIRAPPANE_TANKS:
        valid = ", ".join(TOPOLOGICAL_ORDER)
        raise ValueError(f"Unknown tank_id '{tank_id}'. Expected one of: {valid}")
    return cast(TankId, tank_id)


def _peak_24h_rain_mm(series: list[float]) -> float:
    if not series:
        return 0.0
    if len(series) <= 24:
        return round(sum(series), 2)
    best = 0.0
    window = sum(series[:24])
    best = window
    for idx in range(24, len(series)):
        window += series[idx] - series[idx - 24]
        if window > best:
            best = window
    return round(best, 2)


@mcp_server.tool()
def get_thirappane_specs() -> dict[str, Any]:
    """Return all 6 IWMI RR-48 Thirappane cascade tank static specs in topological order."""
    specs = get_tank_specs_ordered()
    return {
        "cascade_name": "Thirappane 6-Tank Cascade (Anuradhapura, Sri Lanka)",
        "topological_order": list(TOPOLOGICAL_ORDER),
        "tank_count": len(specs),
        "total_capacity_m3": round(sum(s.capacity_m3 for s in specs), 2),
        "total_command_ha": round(sum(s.command_ha for s in specs), 2),
        "tanks": [spec.model_dump() for spec in specs],
    }


@mcp_server.tool()
def compute_small_sluice_physics_proof(
    tank_id: str,
    storm_rain_mm_24h: float = 300.0,
) -> dict[str, Any]:
    """Compute exact Ponrajah (1984) 24h sorowwa drain capacity vs. storm runoff proof."""
    tid = _validate_tank_id(tank_id)
    proof = _HYDROLOGY_ENGINE.compute_small_sluice_physics_proof(
        tid,
        storm_rain_mm_24h=float(storm_rain_mm_24h),
    )
    return proof.model_dump()


@mcp_server.tool()
def run_cascade_water_balance(
    scenario_key: str = "cyclone_ditwah_72h",
    hours: int = 24,
) -> dict[str, Any]:
    """Run deterministic IWMI RR-48 hourly water-balance ODE simulation over a Thirappane scenario."""
    scenario = load_scenario(scenario_key)
    clamped_hours = max(1, min(int(hours), len(scenario.rainfall_series_mm_hr)))
    rain_slice = scenario.rainfall_series_mm_hr[:clamped_hours]
    sim = _HYDROLOGY_ENGINE.run_horizon(
        initial_states=scenario.initial_states,
        rainfall_series_mm_hr=rain_slice,
        sluice_notches_by_tank=scenario.recommended_baseline_notches,
        regime=scenario.regime,
        dt_hours=scenario.dt_hours,
        evap_mm_day=scenario.evap_mm_day,
    )
    return {
        "scenario_key": scenario.key,
        "scenario_title": scenario.title,
        "rainfall_source": scenario.rainfall_source,
        "regime": sim.regime,
        "hours_simulated": clamped_hours,
        "total_rain_mm": round(sum(rain_slice), 2),
        "cascade_mass_balance_error_m3": sim.cascade_mass_balance_error_m3,
        "min_freeboard_m": sim.min_freeboard_m,
        "peak_water_level_m": sim.peak_water_level_m,
        "peak_spill_m3s": sim.peak_spill_m3s,
        "first_spill_hour": sim.first_spill_hour,
        "total_spill_volume_m3": sim.total_spill_volume_m3,
        "total_sluice_release_m3": sim.total_sluice_release_m3,
        "final_states": {tid: st.model_dump() for tid, st in sim.final_states.items()},
    }


@mcp_server.tool()
def optimize_cascade_cpsat(
    scenario_key: str = "cyclone_ditwah_72h",
    regime: str | None = None,
    available_crews: int = 2,
    forecast_rain_24h_mm: float | None = None,
    states_override: list[dict[str, Any]] | None = None,
    bids_override: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run Google OR-Tools CP-SAT optimization enforcing physical & ecological invariants."""
    scenario = load_scenario(scenario_key)
    eff_regime = cast(RegimeMode, regime or scenario.regime)
    eff_rain = (
        float(forecast_rain_24h_mm)
        if forecast_rain_24h_mm is not None
        else _peak_24h_rain_mm(scenario.rainfall_series_mm_hr)
    )
    states: dict[TankId, TankDynamicState] | list[TankDynamicState]
    if states_override:
        states = [TankDynamicState.model_validate(item) for item in states_override]
    else:
        states = scenario.initial_states

    bids: list[TankBidProposal] | None = (
        [TankBidProposal.model_validate(item) for item in bids_override] if bids_override else None
    )

    result = _CASCADE_OPTIMIZER.optimize_cascade(
        specs=get_tank_specs_ordered(),
        states=states,
        forecast_rain_24h_mm=eff_rain,
        regime=eff_regime,
        bids=bids,
        available_crews=max(0, int(available_crews)),
    )
    return result.model_dump()


@mcp_server.tool()
def prove_sluice_counterfactual(
    tank_id: str,
    force_notch: int,
    scenario_key: str = "cyclone_ditwah_72h",
    regime: str | None = None,
    forecast_rain_24h_mm: float | None = None,
    states_override: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Prove exact physical/ecological consequences of forcing `tank_id` to `force_notch` in CP-SAT."""
    tid = _validate_tank_id(tank_id)
    scenario = load_scenario(scenario_key)
    eff_regime = cast(RegimeMode, regime or scenario.regime)
    eff_rain = (
        float(forecast_rain_24h_mm)
        if forecast_rain_24h_mm is not None
        else _peak_24h_rain_mm(scenario.rainfall_series_mm_hr)
    )
    states: dict[TankId, TankDynamicState] | list[TankDynamicState]
    if states_override:
        states = [TankDynamicState.model_validate(item) for item in states_override]
    else:
        states = scenario.initial_states

    proof = _CASCADE_OPTIMIZER.prove_counterfactual(
        specs=get_tank_specs_ordered(),
        states=states,
        forecast_rain_24h_mm=eff_rain,
        regime=eff_regime,
        query_tank_id=tid,
        force_notch=int(force_notch),
    )
    return proof.model_dump()


@mcp_server.tool()
def get_sar_virtual_sensor_state(tank_id: str) -> dict[str, Any]:
    """Read real Sentinel-1C/1D SAR virtual-sensor state & weed-uncertainty profile for a tank."""
    tid = _validate_tank_id(tank_id)
    sar_path = _sar_json_path()
    if not sar_path.is_file():
        raise FileNotFoundError(f"Required SAR dataset missing at {sar_path}")

    payload = json.loads(sar_path.read_text(encoding="utf-8"))
    raw_obs = payload.get("observations", [])
    tank_obs = [
        SarObservation.model_validate(item) for item in raw_obs if item.get("tank_id") == tid
    ]
    tank_obs.sort(key=lambda o: o.pass_iso)
    if not tank_obs:
        raise ValueError(f"No SAR observations found for tank '{tid}' in {sar_path.name}")

    alphaearth = payload.get("alphaearth_catchment_profile", {})
    weed_audit = alphaearth.get("weed_and_uncertainty_audit_2026_09_05", {}).get(tid, {})
    return {
        "tank_id": tid,
        "dataset_file": str(sar_path.name),
        "observation_count": len(tank_obs),
        "latest_observation": tank_obs[-1].model_dump(),
        "observations": [obs.model_dump() for obs in tank_obs],
        "sar_physical_limitations": payload.get("sar_physical_limitations", {}),
        "weed_and_uncertainty_audit": weed_audit,
        "provenance": {
            "primary_live_pipeline": payload.get("provenance", {}).get("primary_live_pipeline", ""),
            "stac_overpasses_live_verified": payload.get("provenance", {}).get(
                "stac_overpasses_live_verified", 0
            ),
            "observation_source_mode": payload.get("provenance", {}).get(
                "observation_source_mode", "gee_cached_thirappane"
            ),
        },
    }


def _run_coro_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Execute an async coroutine safely from synchronous contexts (even inside an active loop)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _extract_mcp_result(call_result: Any) -> dict[str, Any]:
    if getattr(call_result, "is_error", False):
        err_texts = [
            getattr(block, "text", str(block)) for block in (getattr(call_result, "content", None) or [])
        ]
        raise RuntimeError(f"MCP tool execution error: {' '.join(err_texts)}")

    structured = getattr(call_result, "structured_content", None)
    if isinstance(structured, dict):
        return structured

    blocks = getattr(call_result, "content", None) or []
    for block in blocks:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text.strip():
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
            return {"result": parsed}
    return {}


async def list_wired_mcp_tools_async() -> list[dict[str, Any]]:
    """List all tools registered on the wired `ellanga-hydrology-mcp` server."""
    tools = await mcp_server.list_tools()
    return [
        {
            "name": t.name,
            "description": t.description or "",
            "input_schema": getattr(t, "input_schema", {}),
        }
        for t in tools
    ]


def list_wired_mcp_tools() -> list[dict[str, Any]]:
    """Synchronously list all registered tools on `ellanga-hydrology-mcp`."""
    return _run_coro_sync(list_wired_mcp_tools_async())


async def invoke_mcp_tool_async(name: str, **kwargs: Any) -> dict[str, Any]:
    """Invoke a registered `ellanga-hydrology-mcp` tool by name through the MCP server."""
    with _TRACER.start_as_current_span(f"ellanga.mcp.tool.{name}") as span:
        span.set_attribute("mcp.server.name", mcp_server.name)
        span.set_attribute("mcp.tool.name", name)
        clean_args = {k: v for k, v in kwargs.items() if v is not None}
        raw_result = await mcp_server.call_tool(name, clean_args)
        parsed = _extract_mcp_result(raw_result)
        span.set_attribute("mcp.tool.ok", True)
        return parsed


def invoke_mcp_tool(name: str, **kwargs: Any) -> dict[str, Any]:
    """Synchronously invoke a registered `ellanga-hydrology-mcp` tool through the MCP server."""
    return _run_coro_sync(invoke_mcp_tool_async(name, **kwargs))


def get_mcp_asgi_app() -> Any:
    """Return the Streamable HTTP ASGI app for mounting `ellanga-hydrology-mcp` inside FastAPI."""
    return mcp_server.streamable_http_app()
