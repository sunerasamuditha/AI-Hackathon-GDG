# Ellanga tank sensor node (ESP32-S3)

A water-level node for village tanks. It measures the water level, signs every reading with HMAC-SHA256 and
posts it to Ellanga (`POST /api/edge/telemetry`). The server checks the signature and the sequence number,
filters the level with a Kalman filter and shows the reading live on the map, in the tank's panel and on
**How it works → Live tank sensor**.

**Status:** the firmware and the server path are written and tested; the server endpoint is live on Cloud Run.
The node has been designed for a bench test (a bucket of water on a desk). A field trial on a real tank is
the next step, and the app says so.

## What the server does with a reading

1. Rejects it unless the HMAC-SHA256 signature matches (`EDGE_HMAC_SECRET`, kept in Secret Manager).
2. Rejects it unless its `seq_no` is higher than the last one from that device (no replays, even after a
   server restart: the last sequence numbers are reloaded from Firestore).
3. Runs a two-state Kalman filter (level and rate of rise). A sudden jump of more than 25 cm, such as a splash
   on the sensor, is flagged `TRANSIENT_GLITCH` and ignored; a sustained rise faster than 15 cm/h is
   `RAPID_SURGE`.
4. Stores the reading (Firestore on Cloud Run) and shows it. Readings are measurements: they never change the
   cyclone and drought replays.

## Parts (about US$35 for a bench node, about US$75 for a field node)

| Part | Bench / demo | Field |
| --- | --- | --- |
| Microcontroller | ESP32-S3 DevKitC-1 | same, in an IP65 box |
| Level sensor | JSN-SR04T waterproof ultrasonic (or HC-SR04P on a desk) | JSN-SR04T or DFRobot A02YYUW inside a 2" PVC stilling pipe |
| Rain | push button on GPIO 10 (each press = one bucket tip) | tipping-bucket rain gauge (0.2794 mm per tip) |
| Bund toe moisture | capacitive soil-moisture strip | same, buried at the bund toe |
| Power | USB-C power bank | 3.2 V LiFePO4 cell, 6 V 2 W solar panel, charger |
| Link | phone hotspot / Wi-Fi | Wi-Fi where there is coverage; LoRa (SX1278) to a village gateway, or a SIM7600 GSM modem |

## Wiring

| Signal | ESP32-S3 pin | Notes |
| --- | --- | --- |
| Ultrasonic TRIG | GPIO 4 | |
| Ultrasonic ECHO | GPIO 5 | The JSN-SR04T runs on 5 V and its echo is 5 V: use a divider (1 kΩ / 2 kΩ) to bring it to 3.3 V |
| Ultrasonic VCC / GND | 5V / GND | |
| Moisture strip | GPIO 1 (ADC1) | ADC1 only: ADC2 does not work while Wi-Fi is on |
| Battery divider | GPIO 2 (ADC1) | 100 kΩ / 100 kΩ |
| Rain gauge or button | GPIO 10 to GND | internal pull-up, 50 ms debounce |

## Configure and flash

1. Arduino IDE with the **esp32 by Espressif** board package; board **ESP32S3 Dev Module**.
2. In `esp32_tank_node.ino` set:
   - `WIFI_SSID`, `WIFI_PASSWORD`
   - `ELLANGA_HMAC_SECRET`: the same value as the service's `EDGE_HMAC_SECRET` (never commit it)
   - `ELLANGA_TANK_ID`: a tank id from `GET /api/registry` (default `way-195256689`, Bulankulama Lake)
   - `ELLANGA_DEVICE_ID`: keep `bench` in the name for a bench demo
   - `SENSOR_MOUNT_HEIGHT_M`: the sensor's height above the sill (or above the container floor on a bench)
   - `LEVEL_SENSOR_MODE`: `LEVEL_SENSOR_JSNSR04T` (default), `LEVEL_SENSOR_HCSR04P` or `LEVEL_SENSOR_HX710B`
3. Upload at 115200 baud and open the serial monitor: each reading prints the level, the filtered level, the
   classification and the HTTP status (200 accepted, 401 rejected).

**Calibrate:** with the container empty, the level should read about 0. Pour in 10 cm of water and check the
reading rises by 0.10 m. Adjust `SENSOR_MOUNT_HEIGHT_M` if needed.

## Without hardware: the simulator

`scripts/edge_simulator.py` signs readings exactly like the firmware (same canonical string, same HMAC, rising
sequence numbers) and marks them `is_hardware: false` with `sim` in the device id.

```bash
make sensor-sim                                                  # local server
EDGE_HMAC_SECRET=... uv run python scripts/edge_simulator.py \
  --url https://ellanga-vqnlbkvnjq-el.a.run.app --profile storm   # the live service
```

The `storm` profile includes a deliberate 60 cm splash at reading 12: watch the filter flag it as
`TRANSIENT_GLITCH` and keep the filtered level steady.

## Demonstrating it at the finals

The bucket demo takes two minutes and works on a table:

1. **Before:** flash the node with the hotspot's Wi-Fi details and `SENSOR_MOUNT_HEIGHT_M` set to the sensor's
   height above the bucket floor. Tape the sensor to a stick or a ruler across the top of a clear bucket,
   facing down. Open **How it works → Live tank sensor** on the projector.
2. **Show:** the status turns **Live** within seconds. Pour water in: the level and the filtered level rise on
   the chart, the trend reads "Rising … cm/h", and the map shows a **Live sensor** badge on the tank.
3. **Explain:** "Each reading is signed. A forged or replayed packet is rejected (show one with the wrong
   secret: 401). Splash the water and the filter ignores the spike."
4. **Be clear:** "This is our bench prototype. Next we mount it in a stilling pipe on a real tank and test it
   through a monsoon, then add LoRa or GSM for tanks without Wi-Fi."

If the node is not with you, run the simulator against the live service instead and say it is the simulator.
In the recorded video, show the bench node or the simulator for a few seconds and label it as such.

## Wire format (shared with the server and the simulator)

Canonical string signed with HMAC-SHA256 (lowercase hex digest in `hmac_sha256`):

```text
{tank_id}|{device_id}|{seq_no}|{ts_epoch_ms}|{water_level_m:.4f}|{rainfall_mm_hr:.2f}|{toe_moisture_pct:.2f}
```

```json
{
  "tank_id": "way-195256689",
  "device_id": "esp32s3-bench-01",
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

The server's tests for this path are in `apps/api/tests/test_edge.py`.
