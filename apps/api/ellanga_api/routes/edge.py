"""Edge routes: signed water-level telemetry from tank sensors (ESP32-S3 firmware or the virtual emitter).

Packets are authenticated with HMAC-SHA256, replays are rejected by a per-device sequence number, and each
accepted reading updates a per-tank Kalman filter. Readings are shown as measurements, never mixed into
the scenario replays. Accepted readings are also written to Firestore (when enabled) and reloaded at start-up.
"""

from __future__ import annotations

import datetime as dt
import threading
from collections import deque
from typing import Any

from ellanga_contracts.models import SignedEdgeTelemetry
from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/api/edge", tags=["edge"])
_lock = threading.Lock()
_readings_lock = threading.Lock()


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
    reading["received_utc"] = dt.datetime.now(dt.UTC).isoformat()
    with _readings_lock:  # the sensor panel reads this buffer from other threads every few seconds
        request.app.state.edge_readings.append(reading)
    request.app.state.store.save("edge_readings", {**reading, "at_utc": reading["received_utc"]})
    return {"accepted": True, "reason": result.reason, "reading": reading}


@router.get("/readings")
def readings(request: Request, tank_id: str | None = None, limit: int = 120) -> dict[str, Any]:
    """Latest accepted readings, newest first, with a per-tank summary for the map and the sensor panel."""
    with _readings_lock:  # snapshot: iterating a deque while a reading is appended raises RuntimeError
        snapshot = list(request.app.state.edge_readings)
    items = [r for r in snapshot if tank_id is None or r["tank_id"] == tank_id]
    newest = list(reversed(items))[: max(1, min(limit, 500))]
    tanks: dict[str, dict[str, Any]] = {}
    for r in newest:
        t = tanks.setdefault(r["tank_id"], {"tank_id": r["tank_id"], "count": 0, "latest": r})
        t["count"] += 1
    return {
        "readings": newest,
        "tanks": list(tanks.values()),
        "server_utc": dt.datetime.now(dt.UTC).isoformat(),
    }


def make_processor(basin: Any, secret: str) -> Any:
    from ellanga_api.edge.telemetry import EdgeTelemetryProcessor

    crests = {tid: spec.spill_crest_m for tid, spec in basin.registry.specs.items()}
    return EdgeTelemetryProcessor(secret=secret, spill_crest_by_tank=crests)


def readings_buffer() -> deque[dict[str, Any]]:
    return deque(maxlen=1000)
