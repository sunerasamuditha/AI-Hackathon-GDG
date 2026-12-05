"""Signed tank-sensor simulator: posts water-level readings exactly as the ESP32 node does.

Use it to demonstrate the live sensor path without hardware. Every packet carries the same canonical
HMAC-SHA256 signature and strictly increasing sequence number as the firmware, so the server checks it the
same way (wrong secret -> 401, replayed packet -> 401). Packets are marked is_hardware=false and the device id
says "sim", so the app never presents them as a physical sensor.

    # local server (uses the local development secret)
    uv run python scripts/edge_simulator.py

    # the live Cloud Run service (the secret comes from your environment, never from the command line)
    EDGE_HMAC_SECRET=... uv run python scripts/edge_simulator.py --url https://<service>.run.app

Profiles: "rise" (a tank filling after heavy rain, the default), "storm" (fast rise with a splash glitch the
Kalman filter rejects), "steady" (calm water). The curve is deterministic, so a demo is repeatable.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from ellanga_api.edge.telemetry import compute_telemetry_hmac  # noqa: E402

LOCAL_DEV_SECRET = "ellanga-local-dev-hmac-secret-rotate-in-prod"


def level_at(profile: str, i: int, start: float) -> tuple[float, float]:
    """Water level (m) and rain (mm/h) for reading i, from a smooth deterministic curve plus sensor ripple."""
    ripple = 0.006 * math.sin(i * 1.7) + 0.003 * math.sin(i * 4.1)
    if profile == "steady":
        return start + ripple, 0.0
    if profile == "storm":
        level = start + 0.012 * i + ripple
        if i == 12:  # a splash on the sensor: the filter should reject it as a glitch
            level += 0.6
        return level, 35.0 + 15.0 * math.sin(i / 6.0)
    return start + 0.006 * i + ripple, 12.0 + 6.0 * math.sin(i / 5.0)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", default="http://127.0.0.1:8000", help="Ellanga service base URL")
    ap.add_argument("--tank", default="way-195256689", help="tank id from /api/registry (Bulankulama Lake)")
    ap.add_argument("--device", default="esp32s3-sim-01", help="device id (keep 'sim' in it)")
    ap.add_argument("--profile", choices=("rise", "storm", "steady"), default="rise")
    ap.add_argument("--start", type=float, default=2.6, help="starting water level in metres")
    ap.add_argument("--interval", type=float, default=3.0, help="seconds between readings")
    ap.add_argument("--count", type=int, default=60, help="number of readings to send")
    args = ap.parse_args()

    secret = os.getenv("EDGE_HMAC_SECRET", "")
    local = args.url.startswith(("http://127.0.0.1", "http://localhost"))
    if not secret:
        if not local:
            raise SystemExit("Set EDGE_HMAC_SECRET in your environment to post to a deployed service.")
        secret = LOCAL_DEV_SECRET
    url = args.url.rstrip("/") + "/api/edge/telemetry"
    seq0 = int(time.time()) * 10  # strictly increasing across runs, like the firmware's boot counter
    print(f"Posting {args.count} signed readings for {args.tank} to {url} every {args.interval:g} s")
    with httpx.Client(timeout=10) as client:
        for i in range(args.count):
            level, rain = level_at(args.profile, i, args.start)
            fields = {
                "tank_id": args.tank,
                "device_id": args.device,
                "seq_no": seq0 + i,
                "ts_epoch_ms": int(time.time() * 1000),
                "water_level_m": round(max(0.0, level), 4),
                "rainfall_mm_hr": round(max(0.0, rain), 2),
                "toe_moisture_pct": round(40.0 + 0.25 * i, 2),
                "battery_mv": 4100,
                "kalman_residual_m": 0.0,
                "is_hardware": False,
            }
            fields["hmac_sha256"] = compute_telemetry_hmac(fields, secret)
            resp = client.post(url, json=fields)
            if resp.status_code == 200:
                r = resp.json()["reading"]
                print(
                    f"  #{i + 1:>3} seq={fields['seq_no']} level={fields['water_level_m']:.3f} m "
                    f"filtered={r['kalman_level_m']:.3f} m class={r['classification']}"
                )
            else:
                print(f"  #{i + 1:>3} rejected ({resp.status_code}): {resp.text[:160]}")
            if i < args.count - 1:
                time.sleep(args.interval)


if __name__ == "__main__":
    main()
