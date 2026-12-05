"""Ellanga Edge Telemetry: HMAC-SHA256 signing, replay guard, 2-state Kalman Filter & Virtual Tank Emitter.

Wire-identical to `firmware/esp32_tank_node/esp32_tank_node.ino`:
  - Transport: HTTPS/JSON `POST /api/edge/telemetry`
  - Auth & anti-replay: HMAC-SHA256 over canonical pipe-delimited telemetry string + strict monotonic `seq_no`
  - State estimation: 2-state Kinematic Kalman Filter x_k = [h_k, dh_dt_k]^T (level + vertical rise rate)
  - Zero randomness: 100% deterministic math and serialization
"""

from __future__ import annotations

import hashlib
import hmac
import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from ellanga_contracts.models import SignedEdgeTelemetry, TankDynamicState, TankId
from pydantic import BaseModel, Field

DEFAULT_EDGE_HMAC_SECRET = "ellanga-local-dev-hmac-secret-rotate-in-prod"

TelemetryClassification = Literal[
    "NOMINAL",
    "TRANSIENT_GLITCH",
    "RAPID_SURGE",
    "SEEPAGE_RAMP",
]

# Default Thirappane cascade spill crests (m) from IWMI RR-48 for elevated-head seepage gating.
DEFAULT_SPILL_CREST_M_BY_TANK: dict[TankId, float] = {
    "badugama": 2.44,
    "vendarankulama": 3.20,
    "bulankulama": 3.65,
    "meegassegama": 3.64,
    "alisthana": 3.10,
    "thirappane": 4.40,
}

_SEEPAGE_BASE_MOISTURE_PCT: dict[str, float] = {
    "none": 28.0,
    "watch": 58.0,
    "elevated": 78.0,
    "critical": 90.0,
}


def get_edge_hmac_secret() -> str:
    """Return configured HMAC-SHA256 edge telemetry signing secret from environment."""
    return os.getenv("EDGE_HMAC_SECRET", DEFAULT_EDGE_HMAC_SECRET)


def _normalize_float(value: float) -> float:
    """Convert value to float and normalize -0.0 to +0.0 for deterministic canonical formatting."""
    return float(value) + 0.0


def canonical_telemetry_string(payload: Mapping[str, Any] | SignedEdgeTelemetry) -> str:
    """Build the canonical deterministic pipe-delimited signing string shared with ESP32-S3.

    Format:
        tank_id|device_id|seq_no|ts_epoch_ms|water_level_m:.4f|rainfall_mm_hr:.2f|toe_moisture_pct:.2f
    """
    data = payload.model_dump() if isinstance(payload, SignedEdgeTelemetry) else payload
    tank_id = str(data["tank_id"])
    device_id = str(data["device_id"])
    seq_no = int(data["seq_no"])
    ts_epoch_ms = int(data["ts_epoch_ms"])
    water_level_m = _normalize_float(data["water_level_m"])
    rainfall_mm_hr = _normalize_float(data["rainfall_mm_hr"])
    toe_moisture_pct = _normalize_float(data["toe_moisture_pct"])
    return (
        f"{tank_id}|{device_id}|{seq_no}|{ts_epoch_ms}|"
        f"{water_level_m:.4f}|{rainfall_mm_hr:.2f}|{toe_moisture_pct:.2f}"
    )


def compute_telemetry_hmac(
    payload_dict: Mapping[str, Any] | SignedEdgeTelemetry,
    secret: str,
) -> str:
    """Compute canonical lowercase hex HMAC-SHA256 digest for an edge telemetry payload."""
    if not secret:
        raise ValueError("HMAC secret must be a non-empty string")
    canonical = canonical_telemetry_string(payload_dict)
    return hmac.new(
        secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def sign_telemetry(
    telem_fields: Mapping[str, Any],
    secret: str,
) -> SignedEdgeTelemetry:
    """Sign raw telemetry fields with HMAC-SHA256 and validate against `SignedEdgeTelemetry`."""
    payload = dict(telem_fields)
    payload["hmac_sha256"] = compute_telemetry_hmac(payload, secret)
    return SignedEdgeTelemetry.model_validate(payload)


def verify_telemetry_packet(
    packet: SignedEdgeTelemetry,
    secret: str,
    last_seq_by_device: dict[str, int],
) -> tuple[bool, str]:
    """Verify packet authenticity (constant-time HMAC-SHA256) and monotonic `seq_no` replay guard.

    Security invariant: `last_seq_by_device` is mutated ONLY after both the HMAC check
    and strict monotonic sequence check (`seq_no > last_seq`) succeed, preventing
    unauthenticated replay-table poisoning attacks.
    """
    if not secret:
        return (False, "missing_hmac_secret")

    expected_hex = compute_telemetry_hmac(packet, secret)
    provided_hex = packet.hmac_sha256.strip().lower()
    if not hmac.compare_digest(provided_hex, expected_hex):
        return (False, "invalid_hmac_signature")

    last_seq = last_seq_by_device.get(packet.device_id)
    if last_seq is not None and packet.seq_no <= last_seq:
        return (
            False,
            f"replay_detected: device={packet.device_id} seq_no={packet.seq_no} <= last_seq={last_seq}",
        )

    last_seq_by_device[packet.device_id] = packet.seq_no
    return (True, "ok")


class KalmanEstimate(BaseModel):
    """Output of a single deterministic 2-state Kinematic Kalman Filter step."""

    filtered_level_m: float
    dh_dt_m_per_hr: float
    innovation_residual_m: float
    kalman_gain_level: float = 0.0
    kalman_gain_rate: float = 0.0
    innovation_variance_m2: float = Field(ge=0.0, default=0.0)
    classification: TelemetryClassification = "NOMINAL"
    active_flags: list[TelemetryClassification] = Field(default_factory=list)
    glitch_rejected: bool = False
    toe_moisture_pct: float = Field(ge=0.0, le=100.0, default=0.0)
    moisture_delta_pct: float = 0.0


class TankKalmanFilter:
    """Deterministic 2-state Kinematic Kalman Filter for tank level & vertical rate-of-rise.

    State vector:
        x_k = [h_k, dh_dt_k]^T
        where h_k is filtered water level (m) and dh_dt_k is vertical rise rate (m/hr).

    Continuous white-noise acceleration (CWNA) process model over time step dt (hours):
        F(dt) = [[1, dt], [0, 1]]
        Q(dt) = q_a * [[dt^3 / 3, dt^2 / 2], [dt^2 / 2, dt]]
        H     = [1, 0]

    Anomaly classification:
      - `TRANSIENT_GLITCH`: |r_k| > 0.25 m (physically impossible instantaneous jump; gated out of state)
      - `SEEPAGE_RAMP`:     toe_moisture_pct >= 75% AND rising moisture under elevated hydraulic head
      - `RAPID_SURGE`:      dh_dt > 0.15 m/hr sustained across consecutive non-glitch updates
      - `NOMINAL`:          otherwise
    """

    def __init__(
        self,
        *,
        measurement_noise_var: float = 0.0004,
        process_accel_var: float = 0.20,
        initial_rate_var: float = 0.25,
        glitch_threshold_m: float = 0.25,
        rapid_surge_threshold_m_per_hr: float = 0.15,
        surge_sustain_steps: int = 2,
        seepage_moisture_threshold_pct: float = 75.0,
        elevated_head_threshold_m: float | None = None,
        spill_crest_m: float | None = None,
        min_dt_hr: float = 1.0 / 3600.0,
    ) -> None:
        if measurement_noise_var <= 0.0:
            raise ValueError("measurement_noise_var must be positive")
        if process_accel_var <= 0.0:
            raise ValueError("process_accel_var must be positive")
        if surge_sustain_steps < 1:
            raise ValueError("surge_sustain_steps must be >= 1")

        self.measurement_noise_var = float(measurement_noise_var)
        self.process_accel_var = float(process_accel_var)
        self.initial_rate_var = float(initial_rate_var)
        self.glitch_threshold_m = float(glitch_threshold_m)
        self.rapid_surge_threshold_m_per_hr = float(rapid_surge_threshold_m_per_hr)
        self.surge_sustain_steps = int(surge_sustain_steps)
        self.seepage_moisture_threshold_pct = float(seepage_moisture_threshold_pct)
        if elevated_head_threshold_m is not None:
            self.elevated_head_threshold_m = float(elevated_head_threshold_m)
        elif spill_crest_m is not None:
            self.elevated_head_threshold_m = round(0.75 * float(spill_crest_m), 4)
        else:
            self.elevated_head_threshold_m = 1.80
        self.min_dt_hr = float(min_dt_hr)

        # State vector x = [h_m, dh_dt_m_per_hr] and symmetric 2x2 covariance P
        self._initialized: bool = False
        self._h: float = 0.0
        self._dh_dt: float = 0.0
        self._p00: float = self.measurement_noise_var
        self._p01: float = 0.0
        self._p11: float = self.initial_rate_var

        self._surge_streak: int = 0
        self._prev_moisture_pct: float | None = None
        self._last_ts_epoch_ms: int | None = None
        # Rejected readings that agree with each other: after REACQUIRE_AFTER of them the level really moved
        # (a sensor restart, a new mounting, a long outage) and the filter re-anchors instead of locking out.
        self._glitch_streak: int = 0
        self._last_rejected_m: float | None = None

    REACQUIRE_AFTER = 3
    RESET_AFTER_GAP_HR = 6.0
    MAX_RISE_M_PER_HR = 0.5  # gate widens with the time since the last reading

    @property
    def initialized(self) -> bool:
        return self._initialized

    @property
    def level_m(self) -> float:
        return self._h

    @property
    def dh_dt_m_per_hr(self) -> float:
        return self._dh_dt

    def reset(self) -> None:
        """Reset filter state and anomaly tracking history."""
        self._initialized = False
        self._h = 0.0
        self._dh_dt = 0.0
        self._p00 = self.measurement_noise_var
        self._p01 = 0.0
        self._p11 = self.initial_rate_var
        self._surge_streak = 0
        self._prev_moisture_pct = None
        self._last_ts_epoch_ms = None
        self._glitch_streak = 0
        self._last_rejected_m = None

    def update(
        self,
        measured_level_m: float,
        dt_hr: float = 0.25,
        *,
        toe_moisture_pct: float = 0.0,
        rainfall_mm_hr: float = 0.0,
    ) -> KalmanEstimate:
        """Run one predict/gate/update cycle of the 2-state Kinematic Kalman Filter."""
        _ = rainfall_mm_hr  # Retained in signature for telemetry parity; level kinematics drive x_k.
        z = float(measured_level_m)
        moisture = float(toe_moisture_pct)

        if self._initialized and float(dt_hr) > self.RESET_AFTER_GAP_HR:
            self._initialized = False  # a stale state and rate must not be projected across a long outage

        if not self._initialized:
            self._glitch_streak = 0
            self._last_rejected_m = None
            self._initialized = True
            self._h = z
            self._dh_dt = 0.0
            self._p00 = self.measurement_noise_var
            self._p01 = 0.0
            self._p11 = self.initial_rate_var
            self._surge_streak = 0
            self._prev_moisture_pct = moisture
            return KalmanEstimate(
                filtered_level_m=round(self._h, 6),
                dh_dt_m_per_hr=0.0,
                innovation_residual_m=0.0,
                kalman_gain_level=1.0,
                kalman_gain_rate=0.0,
                innovation_variance_m2=self.measurement_noise_var,
                classification="NOMINAL",
                active_flags=[],
                glitch_rejected=False,
                toe_moisture_pct=moisture,
                moisture_delta_pct=0.0,
            )

        dt = max(float(dt_hr), self.min_dt_hr)

        # 1. Kinematic prediction: x_{k|k-1} = F x_{k-1}, P_{k|k-1} = F P_{k-1} F^T + Q(dt)
        h_pred = self._h + dt * self._dh_dt
        dh_dt_pred = self._dh_dt

        dt2 = dt * dt
        dt3 = dt2 * dt
        q00 = self.process_accel_var * (dt3 / 3.0)
        q01 = self.process_accel_var * (dt2 / 2.0)
        q11 = self.process_accel_var * dt

        p00_pred = self._p00 + 2.0 * dt * self._p01 + dt2 * self._p11 + q00
        p01_pred = self._p01 + dt * self._p11 + q01
        p11_pred = self._p11 + q11

        # 2. Innovation & variance
        residual = z - h_pred
        s_var = p00_pred + self.measurement_noise_var

        moisture_delta = moisture - self._prev_moisture_pct if self._prev_moisture_pct is not None else 0.0

        # 3. Innovation gating: reject physically impossible jumps (more than 0.25 m, or more than the fastest
        #    plausible rise over the time since the last reading), unless the jumps agree with each other
        gate = max(self.glitch_threshold_m, self.MAX_RISE_M_PER_HR * dt)
        if abs(residual) > gate:
            agrees = (
                self._last_rejected_m is not None
                and abs(z - self._last_rejected_m) <= self.glitch_threshold_m
            )
            self._glitch_streak = self._glitch_streak + 1 if agrees else 1
            self._last_rejected_m = z
            if self._glitch_streak >= self.REACQUIRE_AFTER:
                self._initialized = False  # the level really moved: re-anchor on it
                return self.update(z, dt, toe_moisture_pct=moisture, rainfall_mm_hr=rainfall_mm_hr)
            # Predict-only propagation keeps state clean and avoids corrupting velocity estimate.
            self._h = h_pred
            self._dh_dt = dh_dt_pred
            self._p00 = p00_pred
            self._p01 = p01_pred
            self._p11 = p11_pred
            return KalmanEstimate(
                filtered_level_m=round(self._h, 6),
                dh_dt_m_per_hr=round(self._dh_dt, 6),
                innovation_residual_m=round(residual, 6),
                kalman_gain_level=0.0,
                kalman_gain_rate=0.0,
                innovation_variance_m2=round(s_var, 8),
                classification="TRANSIENT_GLITCH",
                active_flags=["TRANSIENT_GLITCH"],
                glitch_rejected=True,
                toe_moisture_pct=moisture,
                moisture_delta_pct=round(moisture_delta, 4),
            )

        self._glitch_streak = 0
        self._last_rejected_m = None

        # 4. Kalman gain K = P_{k|k-1} H^T S^{-1}
        k0 = p00_pred / s_var
        k1 = p01_pred / s_var

        # 5. State update
        self._h = h_pred + k0 * residual
        self._dh_dt = dh_dt_pred + k1 * residual

        # 6. Joseph-form covariance update for strict positive-definite symmetry
        one_minus_k0 = 1.0 - k0
        r_var = self.measurement_noise_var
        self._p00 = (one_minus_k0 * one_minus_k0) * p00_pred + (k0 * k0) * r_var
        self._p01 = one_minus_k0 * (p01_pred - k1 * p00_pred) + (k0 * k1) * r_var
        self._p11 = (k1 * k1) * p00_pred - 2.0 * k1 * p01_pred + p11_pred + (k1 * k1) * r_var

        # 7. Anomaly classification on validated posterior state
        if self._dh_dt > self.rapid_surge_threshold_m_per_hr:
            self._surge_streak += 1
        else:
            self._surge_streak = 0

        is_rapid_surge = self._surge_streak >= self.surge_sustain_steps
        is_seepage_ramp = (
            moisture >= self.seepage_moisture_threshold_pct
            and moisture_delta > 0.0
            and self._h >= self.elevated_head_threshold_m
        )
        self._prev_moisture_pct = moisture

        active_flags: list[TelemetryClassification] = []
        if is_seepage_ramp:
            active_flags.append("SEEPAGE_RAMP")
        if is_rapid_surge:
            active_flags.append("RAPID_SURGE")

        classification: TelemetryClassification = active_flags[0] if active_flags else "NOMINAL"

        return KalmanEstimate(
            filtered_level_m=round(self._h, 6),
            dh_dt_m_per_hr=round(self._dh_dt, 6),
            innovation_residual_m=round(residual, 6),
            kalman_gain_level=round(k0, 6),
            kalman_gain_rate=round(k1, 6),
            innovation_variance_m2=round(s_var, 8),
            classification=classification,
            active_flags=active_flags,
            glitch_rejected=False,
            toe_moisture_pct=moisture,
            moisture_delta_pct=round(moisture_delta, 4),
        )

    def update_at_timestamp(
        self,
        measured_level_m: float,
        ts_epoch_ms: int,
        *,
        toe_moisture_pct: float = 0.0,
        rainfall_mm_hr: float = 0.0,
    ) -> KalmanEstimate:
        """Process a reading timestamped in UTC epoch ms, deriving `dt_hr` automatically."""
        if self._last_ts_epoch_ms is None:
            dt_hr = 0.0
        else:
            elapsed_ms = ts_epoch_ms - self._last_ts_epoch_ms
            dt_hr = max(elapsed_ms / 3_600_000.0, self.min_dt_hr)
        self._last_ts_epoch_ms = ts_epoch_ms
        return self.update(
            measured_level_m=measured_level_m,
            dt_hr=dt_hr,
            toe_moisture_pct=toe_moisture_pct,
            rainfall_mm_hr=rainfall_mm_hr,
        )

    def update_from_packet(self, packet: SignedEdgeTelemetry) -> KalmanEstimate:
        """Process a `SignedEdgeTelemetry` packet, deriving `dt_hr` from `ts_epoch_ms`."""
        return self.update_at_timestamp(
            measured_level_m=packet.water_level_m,
            ts_epoch_ms=packet.ts_epoch_ms,
            toe_moisture_pct=packet.toe_moisture_pct,
            rainfall_mm_hr=packet.rainfall_mm_hr,
        )


class TelemetryIngestResult(BaseModel):
    """Combined authentication, replay-guard, and Kalman state estimation result."""

    accepted: bool
    reason: str
    packet: SignedEdgeTelemetry
    kalman: KalmanEstimate | None = None


class EdgeTelemetryProcessor:
    """Stateful verifier + per-tank `TankKalmanFilter` registry for `POST /api/edge/telemetry`."""

    def __init__(
        self,
        secret: str | None = None,
        spill_crest_by_tank: Mapping[TankId, float] | None = None,
    ) -> None:
        self.secret = secret if secret is not None else get_edge_hmac_secret()
        self.last_seq_by_device: dict[str, int] = {}
        self._spill_crest_by_tank: dict[TankId, float] = dict(
            spill_crest_by_tank if spill_crest_by_tank is not None else DEFAULT_SPILL_CREST_M_BY_TANK
        )
        self.filters_by_tank: dict[TankId, TankKalmanFilter] = {}

    def get_filter(self, tank_id: TankId) -> TankKalmanFilter:
        """Return (or lazily construct) the tank's calibrated `TankKalmanFilter`."""
        if tank_id not in self.filters_by_tank:
            crest_m = self._spill_crest_by_tank.get(tank_id)
            self.filters_by_tank[tank_id] = TankKalmanFilter(spill_crest_m=crest_m)
        return self.filters_by_tank[tank_id]

    def ingest(self, packet: SignedEdgeTelemetry) -> TelemetryIngestResult:
        """Authenticate packet, enforce monotonic `seq_no`, and run Kalman state estimation."""
        ok, reason = verify_telemetry_packet(packet, self.secret, self.last_seq_by_device)
        if not ok:
            return TelemetryIngestResult(
                accepted=False,
                reason=reason,
                packet=packet,
                kalman=None,
            )
        estimate = self.get_filter(packet.tank_id).update_from_packet(packet)
        return TelemetryIngestResult(
            accepted=True,
            reason=reason,
            packet=packet,
            kalman=estimate,
        )


def derive_toe_moisture_pct(state: TankDynamicState) -> float:
    """Deterministically map a `TankDynamicState` to physical bund-toe moisture percentage (0-100)."""
    base = _SEEPAGE_BASE_MOISTURE_PCT.get(state.seepage_severity, 28.0)
    fragility_term = min(12.0, max(0.0, state.bund_fragility_rho) * 15.0)
    rain_term = min(8.0, max(0.0, state.rainfall_mm_hr) * 0.08)
    moisture = max(0.0, min(100.0, base + fragility_term + rain_term))
    return round(moisture, 2)


def _iso_to_epoch_ms(timestamp_iso: str) -> int:
    """Convert ISO-8601 timestamp string to UTC epoch milliseconds."""
    normalized = timestamp_iso.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return max(1, int(dt.timestamp() * 1000))


class VirtualTankEmitter:
    """Deterministic Python telemetry emitter wire-identical to the ESP32-S3 HTTPS/JSON sketch.

    Converts any `TankDynamicState` into a signed `SignedEdgeTelemetry` frame (`is_hardware=False`)
    with monotonic `seq_no`, live 2-state Kalman residual, and HMAC-SHA256 signature, and POSTs it
    via `httpx.AsyncClient` to `POST /api/edge/telemetry`.
    """

    def __init__(
        self,
        *,
        secret: str | None = None,
        base_url: str = "http://127.0.0.1:8000",
        endpoint_path: str = "/api/edge/telemetry",
        device_id_prefix: str = "virtual-tank",
        battery_mv: int = 4150,
        timeout_s: float = 10.0,
    ) -> None:
        self.secret = secret if secret is not None else get_edge_hmac_secret()
        self.base_url = base_url.rstrip("/")
        self.endpoint_path = endpoint_path if endpoint_path.startswith("/") else f"/{endpoint_path}"
        self.device_id_prefix = device_id_prefix
        self.battery_mv = int(battery_mv)
        self.timeout_s = float(timeout_s)
        self._seq_by_device: dict[str, int] = {}
        self._kalman_by_tank: dict[TankId, TankKalmanFilter] = {}

    @property
    def target_url(self) -> str:
        return f"{self.base_url}{self.endpoint_path}"

    def _next_seq(self, device_id: str, override_seq: int | None = None) -> int:
        if override_seq is not None:
            current = self._seq_by_device.get(device_id, 0)
            if override_seq > current:
                self._seq_by_device[device_id] = override_seq
            return override_seq
        next_val = self._seq_by_device.get(device_id, 0) + 1
        self._seq_by_device[device_id] = next_val
        return next_val

    def _get_filter(self, tank_id: TankId) -> TankKalmanFilter:
        if tank_id not in self._kalman_by_tank:
            self._kalman_by_tank[tank_id] = TankKalmanFilter(
                spill_crest_m=DEFAULT_SPILL_CREST_M_BY_TANK.get(tank_id)
            )
        return self._kalman_by_tank[tank_id]

    def build_packet(
        self,
        state: TankDynamicState,
        *,
        device_id: str | None = None,
        seq_no: int | None = None,
        ts_epoch_ms: int | None = None,
        toe_moisture_pct: float | None = None,
        water_level_override_m: float | None = None,
        battery_mv: int | None = None,
    ) -> SignedEdgeTelemetry:
        """Build and HMAC-SHA256-sign a `SignedEdgeTelemetry` packet from a `TankDynamicState`."""
        resolved_device_id = device_id or f"{self.device_id_prefix}-{state.tank_id}"
        resolved_seq = self._next_seq(resolved_device_id, override_seq=seq_no)
        resolved_ts_ms = (
            int(ts_epoch_ms) if ts_epoch_ms is not None else _iso_to_epoch_ms(state.timestamp_iso)
        )

        raw_level = (
            float(water_level_override_m)
            if water_level_override_m is not None
            else float(state.water_level_m)
        )
        level_m = round(max(0.0, min(12.0, raw_level)), 4)
        rainfall = round(max(0.0, min(300.0, float(state.rainfall_mm_hr))), 2)
        moisture = (
            round(max(0.0, min(100.0, float(toe_moisture_pct))), 2)
            if toe_moisture_pct is not None
            else derive_toe_moisture_pct(state)
        )
        resolved_battery = int(battery_mv if battery_mv is not None else self.battery_mv)

        # Compute real onboard 2-state Kalman residual identical to ESP32-S3 firmware
        kf = self._get_filter(state.tank_id)
        estimate = kf.update_at_timestamp(
            measured_level_m=level_m,
            ts_epoch_ms=resolved_ts_ms,
            toe_moisture_pct=moisture,
            rainfall_mm_hr=rainfall,
        )

        fields: dict[str, Any] = {
            "tank_id": state.tank_id,
            "device_id": resolved_device_id,
            "seq_no": resolved_seq,
            "ts_epoch_ms": resolved_ts_ms,
            "water_level_m": level_m,
            "rainfall_mm_hr": rainfall,
            "toe_moisture_pct": moisture,
            "battery_mv": resolved_battery,
            "kalman_residual_m": round(estimate.innovation_residual_m, 4),
            "is_hardware": False,
        }
        return sign_telemetry(fields, self.secret)

    async def emit_packet(
        self,
        packet: SignedEdgeTelemetry,
        client: httpx.AsyncClient | None = None,
    ) -> httpx.Response:
        """POST a signed `SignedEdgeTelemetry` packet to `POST /api/edge/telemetry`."""
        headers = {
            "Content-Type": "application/json",
            "X-Ellanga-Device-Id": packet.device_id,
            "X-Ellanga-Signature": packet.hmac_sha256,
        }
        body = packet.model_dump(mode="json")
        if client is not None:
            return await client.post(self.target_url, json=body, headers=headers)
        async with httpx.AsyncClient(timeout=self.timeout_s) as own_client:
            return await own_client.post(self.target_url, json=body, headers=headers)

    async def emit_state(
        self,
        state: TankDynamicState,
        *,
        client: httpx.AsyncClient | None = None,
        device_id: str | None = None,
        seq_no: int | None = None,
        ts_epoch_ms: int | None = None,
        toe_moisture_pct: float | None = None,
        water_level_override_m: float | None = None,
        battery_mv: int | None = None,
    ) -> tuple[SignedEdgeTelemetry, httpx.Response]:
        """Build a signed packet from `TankDynamicState` and POST it to `/api/edge/telemetry`."""
        packet = self.build_packet(
            state,
            device_id=device_id,
            seq_no=seq_no,
            ts_epoch_ms=ts_epoch_ms,
            toe_moisture_pct=toe_moisture_pct,
            water_level_override_m=water_level_override_m,
            battery_mv=battery_mv,
        )
        response = await self.emit_packet(packet, client=client)
        return (packet, response)

    async def emit_cascade(
        self,
        states: Sequence[TankDynamicState],
        *,
        client: httpx.AsyncClient | None = None,
    ) -> list[tuple[SignedEdgeTelemetry, httpx.Response]]:
        """Emit signed telemetry frames for a sequence of tank states over a shared HTTP client."""
        if client is not None:
            results: list[tuple[SignedEdgeTelemetry, httpx.Response]] = []
            for state in states:
                results.append(await self.emit_state(state, client=client))
            return results

        async with httpx.AsyncClient(timeout=self.timeout_s) as own_client:
            results = []
            for state in states:
                results.append(await self.emit_state(state, client=own_client))
            return results
