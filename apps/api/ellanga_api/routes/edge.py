"""Edge routes: signed water-level telemetry from tank sensors (ESP32-S3 firmware or the virtual emitter).

Packets are authenticated with HMAC-SHA256, replays are rejected by a per-device sequence number, and each
accepted reading updates a per-tank Kalman filter. Readings are shown as measurements, never mixed into
the scenario replays.
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Any

from ellanga_contracts.models import SignedEdgeTelemetry
from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/api/edge", tags=["edge"])
_lock = threading.Lock()


@router.post("/telemetry")
def telemetry(packet: SignedEdgeTelemetry, request: Request) -> dict[str, Any]:
    if packet.tank_id not in request.app.state.basin.registry.specs:
        raise HTTPException(status_code=404, detail=f"No tank with id '{packet.tank_id}'")
    with _lock:
        result = request.app.state.edge.ingest(packet)
    if not result.accepted:
        raise HTTPException(status_code=401, detail=f"Telemetry rejected: {result.reason}")
    reading = {
        "tank_id": packet.tank_id,
        "device_id": packet.device_id,
        "seq_no": packet.seq_no,
        "ts_epoch_ms": packet.ts_epoch_ms,
        "water_level_m": packet.water_level_m,
        "rainfall_mm_hr": packet.rainfall_mm_hr,
        "is_hardware": packet.is_hardware,
        "kalman_level_m": result.kalman.filtered_level_m if result.kalman else None,
        "kalman_trend_m_per_hr": result.kalman.dh_dt_m_per_hr if result.kalman else None,
        "classification": result.kalman.classification if result.kalman else None,
    }
    request.app.state.edge_readings.append(reading)
    return {"accepted": True, "reason": result.reason, "reading": reading}


@router.get("/readings")
def readings(request: Request, tank_id: str | None = None) -> dict[str, Any]:
    items = [r for r in request.app.state.edge_readings if tank_id is None or r["tank_id"] == tank_id]
    return {"readings": list(reversed(items))[:100]}


def make_processor(basin: Any, secret: str) -> Any:
    from ellanga_api.edge.telemetry import EdgeTelemetryProcessor

    crests = {tid: spec.spill_crest_m for tid, spec in basin.registry.specs.items()}
    return EdgeTelemetryProcessor(secret=secret, spill_crest_by_tank=crests)


def readings_buffer() -> deque[dict[str, Any]]:
    return deque(maxlen=1000)
