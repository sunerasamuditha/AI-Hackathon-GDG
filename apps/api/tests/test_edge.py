"""Unit tests for Ellanga edge telemetry signing, replay guard, 2-state Kalman Filter & VirtualTankEmitter."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from ellanga_api.edge import (
    EdgeTelemetryProcessor,
    TankKalmanFilter,
    VirtualTankEmitter,
    canonical_telemetry_string,
    compute_telemetry_hmac,
    sign_telemetry,
    verify_telemetry_packet,
)
from ellanga_contracts.models import SignedEdgeTelemetry, TankDynamicState

TEST_SECRET = "ellanga-unit-test-hmac-secret-2026"


def _sample_fields(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "tank_id": "badugama",
        "device_id": "esp32s3-badugama-01",
        "seq_no": 1,
        "ts_epoch_ms": 1_764_382_452_000,
        "water_level_m": 2.315,
        "rainfall_mm_hr": 18.5,
        "toe_moisture_pct": 42.1,
        "battery_mv": 4120,
        "kalman_residual_m": 0.0,
        "is_hardware": True,
    }
    base.update(overrides)
    return base


def _sample_tank_state(**overrides: object) -> TankDynamicState:
    base: dict[str, object] = {
        "tank_id": "meegassegama",
        "timestamp_iso": "2026-11-29T02:00:00Z",
        "storage_m3": 360_000.0,
        "fill_pct": 85.3,
        "water_level_m": 3.41,
        "freeboard_m": 1.23,
        "inflow_m3s": 0.85,
        "outflow_sluice_m3s": 0.22,
        "outflow_spill_m3s": 0.0,
        "rainfall_mm_hr": 24.5,
        "sluice_notch": 3,
        "bund_fragility_rho": 0.25,
        "seepage_severity": "watch",
    }
    base.update(overrides)
    return TankDynamicState.model_validate(base)


class TestHmacAndReplayGuard:
    def test_canonical_string_and_hmac_match_esp32_vector(self) -> None:
        fields = _sample_fields()
        canonical = canonical_telemetry_string(fields)
        assert canonical == "badugama|esp32s3-badugama-01|1|1764382452000|2.3150|18.50|42.10"

        expected = hmac.new(
            TEST_SECRET.encode("utf-8"),
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        digest = compute_telemetry_hmac(fields, TEST_SECRET)
        assert digest == expected
        assert len(digest) == 64

    def test_valid_sign_and_verify(self) -> None:
        last_seq: dict[str, int] = {}
        pkt = sign_telemetry(_sample_fields(seq_no=1), TEST_SECRET)

        ok, reason = verify_telemetry_packet(pkt, TEST_SECRET, last_seq)
        assert ok is True
        assert reason == "ok"
        assert last_seq["esp32s3-badugama-01"] == 1

    def test_tampered_level_fails_hmac_and_does_not_poison_seq_table(self) -> None:
        last_seq: dict[str, int] = {"esp32s3-badugama-01": 5}
        pkt = sign_telemetry(_sample_fields(seq_no=999, water_level_m=2.315), TEST_SECRET)
        tampered = pkt.model_copy(update={"water_level_m": 2.316})

        ok, reason = verify_telemetry_packet(tampered, TEST_SECRET, last_seq)
        assert ok is False
        assert reason == "invalid_hmac_signature"
        # Forged high seq_no must NOT advance replay tracker (DoS protection)
        assert last_seq["esp32s3-badugama-01"] == 5

    @pytest.mark.parametrize(
        ("field_name", "tampered_value"),
        [
            ("rainfall_mm_hr", 99.0),
            ("toe_moisture_pct", 88.0),
            ("seq_no", 2),
            ("ts_epoch_ms", 1_764_382_459_000),
            ("device_id", "esp32s3-badugama-99"),
            ("tank_id", "thirappane"),
        ],
    )
    def test_tampering_any_signed_field_is_rejected(
        self, field_name: str, tampered_value: object
    ) -> None:
        pkt = sign_telemetry(_sample_fields(seq_no=1), TEST_SECRET)
        tampered = pkt.model_copy(update={field_name: tampered_value})

        ok, reason = verify_telemetry_packet(tampered, TEST_SECRET, {})
        assert ok is False
        assert reason == "invalid_hmac_signature"

    def test_wrong_or_empty_secret_rejected(self) -> None:
        pkt = sign_telemetry(_sample_fields(seq_no=1), TEST_SECRET)
        ok_wrong, reason_wrong = verify_telemetry_packet(pkt, "wrong-secret", {})
        assert ok_wrong is False
        assert reason_wrong == "invalid_hmac_signature"

        ok_empty, reason_empty = verify_telemetry_packet(pkt, "", {})
        assert ok_empty is False
        assert reason_empty == "missing_hmac_secret"

    def test_replay_attack_same_or_older_seq_rejected(self) -> None:
        last_seq: dict[str, int] = {}
        pkt_1 = sign_telemetry(_sample_fields(seq_no=10), TEST_SECRET)
        pkt_2 = sign_telemetry(_sample_fields(seq_no=11), TEST_SECRET)
        pkt_old = sign_telemetry(_sample_fields(seq_no=9), TEST_SECRET)

        assert verify_telemetry_packet(pkt_1, TEST_SECRET, last_seq) == (True, "ok")
        assert verify_telemetry_packet(pkt_2, TEST_SECRET, last_seq) == (True, "ok")

        # Exact replay of seq_no=11
        ok_same, reason_same = verify_telemetry_packet(pkt_2, TEST_SECRET, last_seq)
        assert ok_same is False
        assert "replay_detected" in reason_same

        # Older packet seq_no=9
        ok_old, reason_old = verify_telemetry_packet(pkt_old, TEST_SECRET, last_seq)
        assert ok_old is False
        assert "replay_detected" in reason_old
        assert last_seq["esp32s3-badugama-01"] == 11

    def test_replay_tracking_is_scoped_per_device(self) -> None:
        last_seq: dict[str, int] = {}
        dev_a = sign_telemetry(
            _sample_fields(device_id="esp32s3-badugama-01", tank_id="badugama", seq_no=1),
            TEST_SECRET,
        )
        dev_b = sign_telemetry(
            _sample_fields(device_id="esp32s3-thirappane-01", tank_id="thirappane", seq_no=1),
            TEST_SECRET,
        )
        assert verify_telemetry_packet(dev_a, TEST_SECRET, last_seq)[0] is True
        assert verify_telemetry_packet(dev_b, TEST_SECRET, last_seq)[0] is True


class TestTankKalmanFilter:
    def test_catches_instantaneous_0_80m_splash_glitch_without_corrupting_state(self) -> None:
        kf = TankKalmanFilter(spill_crest_m=2.44)

        # Steady nominal readings around 2.00 m
        for level in (2.00, 2.005, 2.00, 1.998):
            est = kf.update(level, dt_hr=0.25, toe_moisture_pct=35.0)
            assert est.classification == "NOMINAL"
            assert est.glitch_rejected is False

        # Instantaneous +0.80 m splash / ultrasonic outlier
        glitch_est = kf.update(2.80, dt_hr=0.25, toe_moisture_pct=35.0)
        assert glitch_est.classification == "TRANSIENT_GLITCH"
        assert glitch_est.glitch_rejected is True
        assert glitch_est.innovation_residual_m == pytest.approx(0.80, abs=0.03)
        # Filtered estimate MUST remain near 2.00 m, NOT pulled up toward 2.80 m
        assert glitch_est.filtered_level_m == pytest.approx(2.00, abs=0.05)
        assert abs(glitch_est.dh_dt_m_per_hr) < 0.05

        # Following valid reading immediately recovers cleanly as NOMINAL
        recovery = kf.update(2.005, dt_hr=0.25, toe_moisture_pct=35.0)
        assert recovery.classification == "NOMINAL"
        assert recovery.glitch_rejected is False
        assert recovery.filtered_level_m == pytest.approx(2.004, abs=0.02)

    def test_catches_negative_sensor_dropout_glitch(self) -> None:
        kf = TankKalmanFilter(spill_crest_m=3.20)
        kf.update(2.50, dt_hr=0.25, toe_moisture_pct=30.0)
        kf.update(2.50, dt_hr=0.25, toe_moisture_pct=30.0)

        drop_est = kf.update(1.75, dt_hr=0.25, toe_moisture_pct=30.0)
        assert drop_est.classification == "TRANSIENT_GLITCH"
        assert drop_est.glitch_rejected is True
        assert drop_est.innovation_residual_m == pytest.approx(-0.75, abs=0.02)
        assert drop_est.filtered_level_m == pytest.approx(2.50, abs=0.02)

    def test_tracks_genuine_steady_monsoon_rise_as_rapid_surge(self) -> None:
        kf = TankKalmanFilter(spill_crest_m=3.64)

        # Establish steady baseline at 2.10 m
        for _ in range(5):
            est = kf.update(2.10, dt_hr=0.25, toe_moisture_pct=42.0)
            assert est.classification == "NOMINAL"

        # Genuine monsoon surge: +0.24 m/hr (+0.06 m per 15 min) over 6 steps
        level = 2.10
        classifications: list[str] = []
        last_est = est
        for _ in range(6):
            level += 0.06
            last_est = kf.update(level, dt_hr=0.25, toe_moisture_pct=45.0, rainfall_mm_hr=48.0)
            classifications.append(last_est.classification)
            assert last_est.glitch_rejected is False
            assert abs(last_est.innovation_residual_m) <= 0.25

        assert "TRANSIENT_GLITCH" not in classifications
        assert classifications[-1] == "RAPID_SURGE"
        assert last_est.dh_dt_m_per_hr == pytest.approx(0.24, abs=0.04)
        assert last_est.filtered_level_m == pytest.approx(level, abs=0.03)

    def test_detects_seepage_ramp_only_under_elevated_head(self) -> None:
        # Elevated head (2.40 m >= 0.75 * 2.44 m = 1.83 m) with rising moisture crossing 75%
        kf_high = TankKalmanFilter(spill_crest_m=2.44)
        kf_high.update(2.38, dt_hr=0.25, toe_moisture_pct=71.0)
        est_ramp = kf_high.update(2.39, dt_hr=0.25, toe_moisture_pct=77.5)
        assert est_ramp.classification == "SEEPAGE_RAMP"
        assert "SEEPAGE_RAMP" in est_ramp.active_flags
        assert est_ramp.moisture_delta_pct == pytest.approx(6.5, abs=0.01)

        # Same rising moisture under LOW head (0.95 m < 1.83 m) must NOT falsely trigger SEEPAGE_RAMP
        kf_low = TankKalmanFilter(spill_crest_m=2.44)
        kf_low.update(0.95, dt_hr=0.25, toe_moisture_pct=71.0)
        est_low = kf_low.update(0.95, dt_hr=0.25, toe_moisture_pct=79.0)
        assert est_low.classification == "NOMINAL"


class TestVirtualTankEmitterAndProcessor:
    def test_virtual_emitter_produces_verifiable_signed_packets(self) -> None:
        emitter = VirtualTankEmitter(secret=TEST_SECRET)
        last_seq: dict[str, int] = {}

        state_1 = _sample_tank_state(
            timestamp_iso="2026-11-29T02:00:00Z",
            water_level_m=3.10,
        )
        state_2 = _sample_tank_state(
            timestamp_iso="2026-11-29T02:15:00Z",
            water_level_m=3.17,
        )

        pkt_1 = emitter.build_packet(state_1)
        pkt_2 = emitter.build_packet(state_2)

        assert pkt_1.is_hardware is False
        assert pkt_2.is_hardware is False
        assert pkt_1.seq_no == 1
        assert pkt_2.seq_no == 2
        assert pkt_2.ts_epoch_ms - pkt_1.ts_epoch_ms == 15 * 60 * 1000
        assert pkt_2.kalman_residual_m == pytest.approx(0.07, abs=0.005)

        assert verify_telemetry_packet(pkt_1, TEST_SECRET, last_seq) == (True, "ok")
        assert verify_telemetry_packet(pkt_2, TEST_SECRET, last_seq) == (True, "ok")
        # Replaying pkt_2 fails strict monotonic check
        assert verify_telemetry_packet(pkt_2, TEST_SECRET, last_seq)[0] is False

    async def test_virtual_emitter_posts_wire_identical_json_over_httpx(self) -> None:
        captured: list[tuple[str, str, dict[str, object], dict[str, str]]] = []
        processor = EdgeTelemetryProcessor(secret=TEST_SECRET)

        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content.decode("utf-8"))
            packet = SignedEdgeTelemetry.model_validate(payload)
            result = processor.ingest(packet)
            captured.append((request.method, request.url.path, payload, dict(request.headers)))
            return httpx.Response(
                status_code=200 if result.accepted else 401,
                json={
                    "accepted": result.accepted,
                    "reason": result.reason,
                    "classification": result.kalman.classification if result.kalman else None,
                },
            )

        transport = httpx.MockTransport(handler)
        emitter = VirtualTankEmitter(secret=TEST_SECRET, base_url="https://ellanga.test")

        states = [
            _sample_tank_state(
                tank_id="badugama",
                timestamp_iso="2026-11-29T02:00:00Z",
                water_level_m=2.10,
            ),
            _sample_tank_state(
                tank_id="badugama",
                timestamp_iso="2026-11-29T02:15:00Z",
                water_level_m=2.16,
            ),
            _sample_tank_state(
                tank_id="badugama",
                timestamp_iso="2026-11-29T02:30:00Z",
                water_level_m=2.22,
            ),
        ]

        async with httpx.AsyncClient(transport=transport) as client:
            results = await emitter.emit_cascade(states, client=client)

        assert len(results) == 3
        assert len(captured) == 3

        for idx, (pkt, resp) in enumerate(results, start=1):
            assert resp.status_code == 200
            body = resp.json()
            assert body["accepted"] is True
            assert pkt.seq_no == idx
            method, path, wire_json, headers = captured[idx - 1]
            assert method == "POST"
            assert path == "/api/edge/telemetry"
            assert wire_json["is_hardware"] is False
            assert headers["x-ellanga-signature"] == pkt.hmac_sha256

        # Sustained +0.24 m/hr rise across the emitted stream triggers RAPID_SURGE on server Kalman
        assert results[-1][1].json()["classification"] == "RAPID_SURGE"

    def test_processor_rejects_tampered_and_replayed_without_touching_kalman(self) -> None:
        processor = EdgeTelemetryProcessor(secret=TEST_SECRET)
        pkt_1 = sign_telemetry(_sample_fields(seq_no=1, water_level_m=2.00), TEST_SECRET)
        res_1 = processor.ingest(pkt_1)
        assert res_1.accepted is True
        assert res_1.kalman is not None
        assert res_1.kalman.filtered_level_m == pytest.approx(2.00)

        # Tampered packet rejected; Kalman filter untouched
        tampered = pkt_1.model_copy(update={"seq_no": 2, "water_level_m": 2.90})
        res_bad = processor.ingest(tampered)
        assert res_bad.accepted is False
        assert res_bad.reason == "invalid_hmac_signature"
        assert res_bad.kalman is None

        # Replay rejected; Kalman filter untouched
        res_replay = processor.ingest(pkt_1)
        assert res_replay.accepted is False
        assert "replay_detected" in res_replay.reason
        assert res_replay.kalman is None
        assert processor.get_filter("badugama").level_m == pytest.approx(2.00)
