"""Basin routes: the real-tank registry, map geometry, scenario plans and tank detail."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter(prefix="/api", tags=["basin"])


def _basin(request: Request) -> Any:
    return request.app.state.basin


@router.get("/registry")
def registry(request: Request) -> dict[str, Any]:
    """Every mapped tank with measured geometry facts, estimated hydraulics and provenance."""
    return _basin(request).registry_payload()


@router.get("/geometry")
def geometry(request: Request) -> dict[str, Any]:
    """Simplified tank outlines (GeoJSON) for the map."""
    return _basin(request).geometry_payload()


@router.get("/flows")
def flows(request: Request) -> dict[str, Any]:
    """Measured drainage paths between tanks (GeoJSON lines) for the map."""
    return _basin(request).flows_payload()


@router.get("/scenarios")
def scenarios(request: Request) -> dict[str, Any]:
    return {"scenarios": _basin(request).scenarios_list()}


@router.get("/scenarios/{key}")
def scenario(key: str, request: Request) -> dict[str, Any]:
    live = getattr(request.app.state, "live", None)
    if key == "live" and live is not None:
        live.ensure_fresh()  # rebuilds inside this request if older than the refresh interval
    try:
        return _basin(request).scenario_payload(key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc


@router.get("/tanks/{tank_id}")
def tank(tank_id: str, request: Request, scenario: str | None = Query(default=None)) -> dict[str, Any]:
    try:
        return _basin(request).tank_payload(tank_id, scenario)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
