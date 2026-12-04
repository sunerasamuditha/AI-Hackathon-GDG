# Ellanga ESP32-S3 Edge Telemetry Bridge (`esp32_tank_node`)

Clean, battle-tested hardware telemetry bridge for Sri Lanka's Thirappane 6-tank cascade digital twin.

## Honest Architecture Principle

Ellanga intentionally **skips** conceptual protocols (`A2A-Lite` CoAP/CBOR) and speculative TinyML dam-failure classifiers. Instead, both the physical **ESP32-S3 field/benchtop node** (`esp32_tank_node.ino`) and the **Python `VirtualTankEmitter`** (`apps/api/ellanga_api/edge/telemetry.py`) speak the exact same wire-level contract:

- **Transport:** HTTPS/JSON `POST /api/edge/telemetry` (matching `SignedEdgeTelemetry` in `packages/contracts/ellanga_contracts/models.py`)
- **Authentication & Anti-Spoofing:** Hardware-accelerated `mbedtls` **HMAC-SHA256** over a canonical deterministic pipe-delimited string
- **Replay Protection:** Strictly monotonic `seq_no` (`seq_no > last_seq_by_device[device_id]`), persisted across power cycles via ESP32 NVS boot blocks
- **Signal Processing:** Deterministic **2-state Kinematic Kalman Filter** ($\mathbf{x}_k = [h_k, \dot{h}_k]^T$) rejecting impossible splash glitches (`|r_k| > 0.25 m`) while tracking sustained monsoon surges (`dh/dt > 0.15 m/hr`) and bund-toe seepage ramps (`toe_moisture_pct >= 75%` rising under elevated head)

---

## Honest Field Spec (~USD 70 BOM) vs. Benchtop Demo Analog (~USD 18 BOM)

| Subsystem | Field Deployment Spec (~USD 70 / tank) | Benchtop Demo Analog (~USD 18 / node) | Why the Split Is Honest |
| :--- | :--- | :--- | :--- |
| **Water Level** | **DFRobot A02YYUW** IP67 waterproof ultrasonic mounted inside a **2" PVC stilling well** (~USD 16) | **HC-SR04P** (3.3 V ultrasonic) OR **HX710B** 24-bit air-column pressure sensor (~USD 4) | Stilling well damps wind chop & tropical insects; benchtop bucket demo reproduces exact millimeter head changes |
| **Rainfall Rate** | **Tipping-bucket reed-switch rain gauge**, 0.2794 mm/tip (~USD 12) | Reed switch / tactile pulse button on `GPIO 10` (~USD 1) | Identical interrupt-driven debounced ISR (`onRainTipISR`) |
| **Bund Toe Seepage** | Subsurface **toe piezometer / optical turbidity + moisture probe** (~USD 14) | **Capacitive soil moisture strip** on `ADC1_CH0` (~USD 2) | Both output calibrated 0–100% saturation readings feeding `SEEPAGE_RAMP` detection |
| **MCU & Backhaul** | **ESP32-S3 + SX1278 433 MHz LoRa** relay to village GSM/Wi-Fi gateway (~USD 11) | **ESP32-S3 DevKitC-1** direct Wi-Fi HTTPS/JSON POST (~USD 7) | LoRa covers 2–5 km tank-to-village links with zero cellular fees; gateway forwards identical `SignedEdgeTelemetry` JSON |
| **Power & Enclosure** | **3.2 V LiFePO4 32700 cell + 6 V 2 W solar panel + MPPT charger** (~USD 11) + IP65 box & 2" PVC fittings (~USD 6) | USB-C 5 V + 2:1 `VBAT` voltage divider (~USD 4) | LiFePO4 tolerates 45 °C dry-zone sun without thermal runaway |
| **Total BOM** | **~USD 70 / tank** (~USD 420 for all 6 Thirappane tanks) | **~USD 18 / benchtop kit** | Same firmware (`esp32_tank_node.ino`), same HMAC-SHA256 & Kalman filter |

---

## Exact ESP32-S3 GPIO Pinout Table

> **Hardware Note:** All analog channels strictly use **ADC1 (`GPIO 1`, `GPIO 2`)** because ESP32-S3 **ADC2** pins conflict with active Wi-Fi transmission.

| Signal | ESP32-S3 Pin | Direction / Mode | Connected Hardware |
| :--- | :--- | :--- | :--- |
| `PIN_TOE_MOISTURE_ADC` | `GPIO 1` (`ADC1_CH0`) | Analog In (12-bit, 11 dB) | Capacitive toe moisture strip (benchtop) / piezometer amplifier (field) |
| `PIN_VBAT_ADC` | `GPIO 2` (`ADC1_CH1`) | Analog In (12-bit, 11 dB) | 100 kΩ / 100 kΩ (2:1) LiFePO4 battery voltage divider |
| `PIN_HCSR04_TRIG` | `GPIO 4` | Digital Out | HC-SR04P 3.3 V ultrasonic trigger (`LEVEL_SENSOR_HCSR04P`) |
| `PIN_HCSR04_ECHO` | `GPIO 5` | Digital In | HC-SR04P 3.3 V echo pulse (use 3.3 V-native HC-SR04P, NOT 5 V HC-SR04) |
| `PIN_HX710B_DOUT` | `GPIO 6` | Digital In | HX710B 24-bit pressure transducer data (`LEVEL_SENSOR_HX710B`) |
| `PIN_HX710B_SCK` | `GPIO 7` | Digital Out | HX710B serial clock |
| `PIN_RAIN_REED_SWITCH` | `GPIO 10` | Digital In (`INPUT_PULLUP`, `FALLING` ISR) | Tipping-bucket reed switch to `GND` (50 ms debounce) |
| `LED_BUILTIN` | Board default (`GPIO 2` fallback) | Digital Out | Transmission heartbeat indicator |
| Power | `3V3` / `GND` | Supply | Common 3.3 V rail for sensors (never feed 5 V into ESP32-S3 GPIOs) |

---

## Wire Contract & Canonical HMAC-SHA256 Specification

### Canonical Signing String (Exact Python & C++ Parity)

```text
{tank_id}|{device_id}|{seq_no}|{ts_epoch_ms}|{water_level_m:.4f}|{rainfall_mm_hr:.2f}|{toe_moisture_pct:.2f}
```

Example:

```text
badugama|esp32s3-badugama-01|100001|1764382452000|2.3150|18.50|42.10
```

Compute `HMAC-SHA256(key=EDGE_HMAC_SECRET, msg=canonical_utf8)` as a 64-character lowercase hex digest and place it in `"hmac_sha256"`.

### Exact JSON Payload (`POST /api/edge/telemetry`)

```json
{
  "tank_id": "badugama",
  "device_id": "esp32s3-badugama-01",
  "seq_no": 100001,
  "ts_epoch_ms": 1764382452000,
  "water_level_m": 2.315,
  "rainfall_mm_hr": 18.5,
  "toe_moisture_pct": 42.1,
  "battery_mv": 4120,
  "kalman_residual_m": 0.0042,
  "is_hardware": true,
  "hmac_sha256": "<64-char lowercase hex>"
}
```

### Onboard & Server Kalman Classifications

| Classification | Condition | Filter Action |
| :--- | :--- | :--- |
| `TRANSIENT_GLITCH` | `|r_k| > 0.25 m` instantaneous impossible jump | Gated (predict-only); outlier does **not** corrupt level or `dh/dt` |
| `SEEPAGE_RAMP` | `toe_moisture_pct >= 75%` AND rising moisture under elevated head (`>= 0.75 * spill_crest_m`) | Posterior updated; triggers bund inspection alert |
| `RAPID_SURGE` | `dh_dt > 0.15 m/hr` sustained for >= 2 consecutive non-glitch updates | Posterior updated; escalates monsoon inflow watch |
| `NOMINAL` | Otherwise | Normal posterior assimilation |

---

## Flashing & Verification Commands

### 1. Flash `esp32_tank_node.ino`
1. Open `firmware/esp32_tank_node/esp32_tank_node.ino` in Arduino IDE (with **esp32 by Espressif Systems** board package, board: `ESP32S3 Dev Module`).
2. Set `WIFI_SSID`, `WIFI_PASSWORD`, `ELLANGA_TELEMETRY_URL`, and `ELLANGA_HMAC_SECRET` (never commit real secrets).
3. Select `LEVEL_SENSOR_HCSR04P` or `LEVEL_SENSOR_HX710B` and upload at 115200 baud.

### 2. Test `POST /api/edge/telemetry` with `curl` (Signed HMAC-SHA256)

```bash
SECRET="${EDGE_HMAC_SECRET:-ellanga-local-dev-hmac-secret-rotate-in-prod}"
TS_MS=$(python3 -c 'import time; print(int(time.time()*1000))')
CANONICAL="badugama|esp32s3-badugama-01|1|${TS_MS}|2.3150|18.50|42.10"
SIG=$(printf '%s' "$CANONICAL" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $NF}')

curl -sS -X POST http://127.0.0.1:8000/api/edge/telemetry \
  -H "Content-Type: application/json" \
  -H "X-Ellanga-Device-Id: esp32s3-badugama-01" \
  -H "X-Ellanga-Signature: ${SIG}" \
  -d "{
    \"tank_id\": \"badugama\",
    \"device_id\": \"esp32s3-badugama-01\",
    \"seq_no\": 1,
    \"ts_epoch_ms\": ${TS_MS},
    \"water_level_m\": 2.315,
    \"rainfall_mm_hr\": 18.5,
    \"toe_moisture_pct\": 42.1,
    \"battery_mv\": 4120,
    \"kalman_residual_m\": 0.0,
    \"is_hardware\": true,
    \"hmac_sha256\": \"${SIG}\"
  }"
```

### 3. Test with Wire-Identical Python `VirtualTankEmitter`

```bash
uv run python -c '
import asyncio
from ellanga_contracts.models import TankDynamicState
from ellanga_api.edge import VirtualTankEmitter

async def main() -> None:
    emitter = VirtualTankEmitter(base_url="http://127.0.0.1:8000")
    state = TankDynamicState(
        tank_id="badugama",
        timestamp_iso="2026-11-29T02:15:00Z",
        storage_m3=21500.0,
        fill_pct=88.1,
        water_level_m=2.315,
        freeboard_m=0.975,
        inflow_m3s=0.12,
        outflow_sluice_m3s=0.05,
        outflow_spill_m3s=0.0,
        rainfall_mm_hr=18.5,
        seepage_severity="watch",
    )
    packet, resp = await emitter.emit_state(state)
    print("POST status:", resp.status_code, "seq:", packet.seq_no, "sig:", packet.hmac_sha256[:16])

asyncio.run(main())
'
```

### 4. Run Automated Edge Unit Tests

```bash
uv run pytest apps/api/tests/test_edge.py -q
```
