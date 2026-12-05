"""Sensor endpoint and drainage paths over HTTP: signed readings accepted, forged or replayed rejected."""

from __future__ import annotations

import time

from ellanga_api.edge.telemetry import compute_telemetry_hmac

SECRET = "test-edge-secret"  # matches the hermetic test settings (conftest.py)


def _packet(tank_id: str, seq: int, level: float, secret: str = SECRET) -> dict:
    fields = {
        "tank_id": tank_id,
        "device_id": "esp32s3-test-01",
        "seq_no": seq,
        "ts_epoch_ms": int(time.time() * 1000),
        "water_level_m": level,
        "rainfall_mm_hr": 5.0,
        "toe_moisture_pct": 40.0,
        "battery_mv": 4100,
        "kalman_residual_m": 0.0,
        "is_hardware": False,
    }
    fields["hmac_sha256"] = compute_telemetry_hmac(fields, secret)
    return fields


def test_signed_reading_is_accepted_and_listed(client):
    tank = client.get("/api/registry").json()["tanks"][0]["id"]
    seq = int(time.time())
    first = client.post("/api/edge/telemetry", json=_packet(tank, seq, 2.10))
    assert first.status_code == 200
    reading = first.json()["reading"]
    assert reading["tank_id"] == tank and reading["kalman_level_m"] is not None
    client.post("/api/edge/telemetry", json=_packet(tank, seq + 1, 2.12))
    listed = client.get("/api/edge/readings").json()
    assert listed["readings"][0]["seq_no"] == seq + 1
    assert any(t["tank_id"] == tank for t in listed["tanks"])


def test_forged_and_replayed_readings_are_rejected(client):
    tank = client.get("/api/registry").json()["tanks"][0]["id"]
    seq = int(time.time()) + 1000
    assert client.post("/api/edge/telemetry", json=_packet(tank, seq, 2.0, secret="wrong")).status_code == 401
    assert client.post("/api/edge/telemetry", json=_packet(tank, seq, 2.0)).status_code == 200
    replay = client.post("/api/edge/telemetry", json=_packet(tank, seq, 2.0))
    assert replay.status_code == 401 and "replay" in replay.json()["detail"]


def test_unknown_tank_is_refused(client):
    assert client.post("/api/edge/telemetry", json=_packet("no-such-tank", 5, 1.0)).status_code == 404


def test_flow_paths_follow_the_registry(client):
    flows = client.get("/api/flows").json()
    ids = {t["id"] for t in client.get("/api/registry").json()["tanks"]}
    assert flows["features"], "no drainage paths"
    for f in flows["features"]:
        assert f["properties"]["id"] in ids
        assert f["properties"]["to"] is None or f["properties"]["to"] in ids
        assert len(f["geometry"]["coordinates"]) >= 2
