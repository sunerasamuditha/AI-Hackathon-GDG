"""Ellanga edge telemetry package: HMAC-SHA256 verification, 2-state Kalman Filter & Virtual Tank Emitter."""

from ellanga_api.edge.telemetry import (
    DEFAULT_EDGE_HMAC_SECRET,
    DEFAULT_SPILL_CREST_M_BY_TANK,
    EdgeTelemetryProcessor,
    KalmanEstimate,
    TankKalmanFilter,
    TelemetryClassification,
    TelemetryIngestResult,
    VirtualTankEmitter,
    canonical_telemetry_string,
    compute_telemetry_hmac,
    derive_toe_moisture_pct,
    get_edge_hmac_secret,
    sign_telemetry,
    verify_telemetry_packet,
)

__all__ = [
    "DEFAULT_EDGE_HMAC_SECRET",
    "DEFAULT_SPILL_CREST_M_BY_TANK",
    "EdgeTelemetryProcessor",
    "KalmanEstimate",
    "TankKalmanFilter",
    "TelemetryClassification",
    "TelemetryIngestResult",
    "VirtualTankEmitter",
    "canonical_telemetry_string",
    "compute_telemetry_hmac",
    "derive_toe_moisture_pct",
    "get_edge_hmac_secret",
    "sign_telemetry",
    "verify_telemetry_packet",
]
