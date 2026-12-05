/*
 * Ellanga Edge Tank Telemetry Node — ESP32-S3 Arduino Sketch
 * ===========================================================
 * Water-level node for Ellanga's basin twin (249 real tanks around Anuradhapura).
 * Tank ids are the registry ids served by GET /api/registry (OpenStreetMap way ids).
 * Bench-tested design; field trials on a real tank are the next step.
 *
 * Protocol:
 *   - HTTPS (or LAN HTTP for local benchtop dev) JSON POST -> /api/edge/telemetry
 *   - Payload schema: exact `SignedEdgeTelemetry` contract (`is_hardware: true`)
 *   - Authentication: hardware-accelerated mbedTLS HMAC-SHA256 over canonical string:
 *       tank_id|device_id|seq_no|ts_epoch_ms|water_level_m:.4f|rainfall_mm_hr:.2f|toe_moisture_pct:.2f
 *   - Anti-replay: strictly monotonic `seq_no` persisted across reboots via NVS boot counter
 *   - Signal processing: onboard 2-state Kinematic Kalman Filter x_k = [h_k, dh_dt_k]^T
 *       identical to `apps/api/ellanga_api/edge/telemetry.py`
 *
 * NO conceptual CoAP/CBOR A2A-Lite, NO speculative TinyML classifiers.
 */

#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <math.h>
#include <mbedtls/md.h>
#include <sys/time.h>
#include <time.h>

// =============================================================================
// 1. User Configuration Placeholders (NEVER commit real credentials!)
// =============================================================================
#define WIFI_SSID               "YOUR_WIFI_SSID"
#define WIFI_PASSWORD           "YOUR_WIFI_PASSWORD"

// Set ELLANGA_USE_TLS to 1 for production HTTPS (Cloud Run / TLS gateway),
// or 0 for local LAN HTTP benchtop testing (e.g., http://192.168.1.50:8000/api/edge/telemetry).
#define ELLANGA_USE_TLS         1
#define ELLANGA_TELEMETRY_URL   "https://ellanga-vqnlbkvnjq-el.a.run.app/api/edge/telemetry"

// Must match `EDGE_HMAC_SECRET` on the Ellanga FastAPI server.
#define ELLANGA_HMAC_SECRET     "REPLACE_WITH_EDGE_HMAC_SECRET"

// Tank & device identity: the tank id must exist in GET /api/registry (default: Bulankulama Lake,
// in the Thirappane area). Use "bench" in the device id for a desk or bucket demo, never a field id.
#define ELLANGA_TANK_ID         "way-195256689"
#define ELLANGA_DEVICE_ID       "esp32s3-bench-01"
#define TANK_SPILL_CREST_M      3.97f   // spill crest above the sill for this tank (registry params.spill_crest_m)

// Telemetry cadence (milliseconds)
#define POST_INTERVAL_MS        10000UL

// Optional PEM Root CA for production HTTPS verification when ELLANGA_USE_TLS == 1.
// Replace with your Cloud Run / Google Trust Services GTS Root R1 PEM in field deployment.
static const char* ELLANGA_ROOT_CA_PEM = nullptr;

// =============================================================================
// 2. Sensor Mode & GPIO Pinout (ESP32-S3 DevKitC-1 — ADC1 pins only for Wi-Fi safety!)
// =============================================================================
#define LEVEL_SENSOR_HCSR04P    1   // 3.3V ultrasonic (desk tests)
#define LEVEL_SENSOR_HX710B     2   // 24-bit air-column hydrostatic pressure transducer
#define LEVEL_SENSOR_JSNSR04T   3   // waterproof ultrasonic (JSN-SR04T / AJ-SR04M, trigger-echo mode) for tanks
#define LEVEL_SENSOR_MODE       LEVEL_SENSOR_JSNSR04T

// Level sensor pins
#define PIN_HCSR04_TRIG         4
#define PIN_HCSR04_ECHO         5
#define PIN_HX710B_DOUT         6
#define PIN_HX710B_SCK          7

// Capacitive bund-toe moisture sensor (ADC1_CH0 — safe while Wi-Fi radio is active)
#define PIN_TOE_MOISTURE_ADC    1

// Battery monitor 2:1 resistor divider (ADC1_CH1)
#define PIN_VBAT_ADC            2

// Tipping-bucket rain gauge reed switch (external pull-up or internal INPUT_PULLUP)
#define PIN_RAIN_REED_SWITCH    10

// Onboard status LED fallback
#ifndef LED_BUILTIN
#define LED_BUILTIN             2
#endif

// =============================================================================
// 3. Sensor Physical Calibration Constants
// =============================================================================
// Ultrasonic mounting height above the tank's sill datum (meters), measured after mounting.
// Water level h = SENSOR_MOUNT_HEIGHT_M - measured_air_gap_m.
// Bench demo: set this to the sensor's height above the container floor (e.g. 0.45 m for a 40 cm bucket).
static constexpr float SENSOR_MOUNT_HEIGHT_M = 4.80f;
// The JSN-SR04T cannot see closer than about 0.22 m: readings inside that blind zone are discarded.
static constexpr float ULTRASONIC_BLIND_ZONE_M = 0.22f;
static constexpr float SPEED_OF_SOUND_M_PER_US = 0.000343f;  // ~343 m/s at 28 C dry-zone ambient

// HX710B hydrostatic calibration (adjust after 2-point dry/known-head bench calibration)
static constexpr long  HX710B_ZERO_OFFSET = 8388608L;
static constexpr float HX710B_COUNTS_PER_METER = 620000.0f;

// Capacitive toe-moisture ADC calibration (12-bit ESP32-S3 ADC: 0..4095)
// Capacitive probes output LOWER voltage when wetter.
static constexpr int MOISTURE_ADC_DRY = 3100;
static constexpr int MOISTURE_ADC_WET = 1250;

// Tipping-bucket rain gauge constant (0.2794 mm = standard 0.011 inch bucket tip)
static constexpr float RAIN_MM_PER_TIP = 0.2794f;
static constexpr uint32_t RAIN_DEBOUNCE_US = 50000UL;

// Battery voltage divider ratio (100k / 100k = 2.0)
static constexpr float VBAT_DIVIDER_RATIO = 2.0f;

// Monotonic fallback epoch if NTP is unavailable on an isolated benchtop LAN
static constexpr uint64_t FALLBACK_EPOCH_MS = 1764374400000ULL;

// =============================================================================
// 4. Rain Gauge Interrupt State
// =============================================================================
static volatile uint32_t g_rain_tips = 0;
static volatile uint32_t g_last_tip_us = 0;

void IRAM_ATTR onRainTipISR() {
  const uint32_t now_us = micros();
  if ((uint32_t)(now_us - g_last_tip_us) >= RAIN_DEBOUNCE_US) {
    g_rain_tips++;
    g_last_tip_us = now_us;
  }
}

// =============================================================================
// 5. 2-State Kinematic Kalman Filter (Identical to Python `TankKalmanFilter`)
// =============================================================================
enum TelemetryClass {
  CLASS_NOMINAL = 0,
  CLASS_TRANSIENT_GLITCH = 1,
  CLASS_RAPID_SURGE = 2,
  CLASS_SEEPAGE_RAMP = 3
};

static const char* classificationToStr(TelemetryClass c) {
  switch (c) {
    case CLASS_TRANSIENT_GLITCH: return "TRANSIENT_GLITCH";
    case CLASS_RAPID_SURGE:      return "RAPID_SURGE";
    case CLASS_SEEPAGE_RAMP:     return "SEEPAGE_RAMP";
    default:                     return "NOMINAL";
  }
}

struct KalmanOutput {
  double filtered_level_m;
  double dh_dt_m_per_hr;
  double residual_m;
  TelemetryClass classification;
  bool glitch_rejected;
};

struct TankKalmanFilter {
  double r_var = 0.0004;               // Measurement variance (sigma = 2 cm)
  double q_accel = 0.20;               // CWNA process acceleration spectral density (m^2/hr^3)
  double glitch_threshold_m = 0.25;    // |r_k| > 0.25 m impossible instantaneous jump
  double surge_threshold_m_hr = 0.15;  // dh/dt > 0.15 m/hr sustained monsoon surge
  int    surge_sustain_steps = 2;
  double seepage_moisture_pct = 75.0;  // Bund toe saturation warning floor
  double elevated_head_m = 0.75 * TANK_SPILL_CREST_M;

  bool   initialized = false;
  double h = 0.0;
  double dh_dt = 0.0;
  double p00 = 0.0004;
  double p01 = 0.0;
  double p11 = 0.25;

  int    surge_streak = 0;
  bool   has_prev_moisture = false;
  double prev_moisture_pct = 0.0;

  KalmanOutput update(double measured_level_m, double dt_hr, double toe_moisture_pct) {
    KalmanOutput out{};

    if (!initialized) {
      initialized = true;
      h = measured_level_m;
      dh_dt = 0.0;
      p00 = r_var;
      p01 = 0.0;
      p11 = 0.25;
      surge_streak = 0;
      has_prev_moisture = true;
      prev_moisture_pct = toe_moisture_pct;

      out.filtered_level_m = h;
      out.dh_dt_m_per_hr = 0.0;
      out.residual_m = 0.0;
      out.classification = CLASS_NOMINAL;
      out.glitch_rejected = false;
      return out;
    }

    const double dt = (dt_hr < (1.0 / 3600.0)) ? (1.0 / 3600.0) : dt_hr;
    const double dt2 = dt * dt;
    const double dt3 = dt2 * dt;

    // 1. Predict
    const double h_pred = h + dt * dh_dt;
    const double dh_dt_pred = dh_dt;

    const double q00 = q_accel * (dt3 / 3.0);
    const double q01 = q_accel * (dt2 / 2.0);
    const double q11 = q_accel * dt;

    const double p00_pred = p00 + 2.0 * dt * p01 + dt2 * p11 + q00;
    const double p01_pred = p01 + dt * p11 + q01;
    const double p11_pred = p11 + q11;

    // 2. Innovation
    const double residual = measured_level_m - h_pred;
    const double s_var = p00_pred + r_var;

    // 3. Innovation gating: reject > 0.25 m instantaneous glitch without corrupting filter state
    if (fabs(residual) > glitch_threshold_m) {
      h = h_pred;
      dh_dt = dh_dt_pred;
      p00 = p00_pred;
      p01 = p01_pred;
      p11 = p11_pred;

      out.filtered_level_m = h;
      out.dh_dt_m_per_hr = dh_dt;
      out.residual_m = residual;
      out.classification = CLASS_TRANSIENT_GLITCH;
      out.glitch_rejected = true;
      return out;
    }

    // 4. Kalman gain & state update
    const double k0 = p00_pred / s_var;
    const double k1 = p01_pred / s_var;

    h = h_pred + k0 * residual;
    dh_dt = dh_dt_pred + k1 * residual;

    // 5. Joseph-form covariance update
    const double one_minus_k0 = 1.0 - k0;
    p00 = (one_minus_k0 * one_minus_k0) * p00_pred + (k0 * k0) * r_var;
    p01 = one_minus_k0 * (p01_pred - k1 * p00_pred) + (k0 * k1) * r_var;
    p11 = (k1 * k1) * p00_pred - 2.0 * k1 * p01_pred + p11_pred + (k1 * k1) * r_var;

    // 6. Anomaly classification
    if (dh_dt > surge_threshold_m_hr) {
      surge_streak++;
    } else {
      surge_streak = 0;
    }

    const double moisture_delta = has_prev_moisture ? (toe_moisture_pct - prev_moisture_pct) : 0.0;
    const bool is_seepage_ramp =
        (toe_moisture_pct >= seepage_moisture_pct) &&
        (moisture_delta > 0.0) &&
        (h >= elevated_head_m);
    const bool is_rapid_surge = (surge_streak >= surge_sustain_steps);

    has_prev_moisture = true;
    prev_moisture_pct = toe_moisture_pct;

    out.filtered_level_m = h;
    out.dh_dt_m_per_hr = dh_dt;
    out.residual_m = residual;
    out.glitch_rejected = false;
    if (is_seepage_ramp) {
      out.classification = CLASS_SEEPAGE_RAMP;
    } else if (is_rapid_surge) {
      out.classification = CLASS_RAPID_SURGE;
    } else {
      out.classification = CLASS_NOMINAL;
    }
    return out;
  }
};

// =============================================================================
// 6. Sensor Drivers (HC-SR04P, HX710B, Capacitive Moisture ADC, Battery ADC)
// =============================================================================
static float clampFloat(float val, float lo, float hi) {
  if (val < lo) return lo;
  if (val > hi) return hi;
  return val;
}

static float readHcsr04pLevelMeters() {
  float samples[5];
  int valid_count = 0;

  for (int i = 0; i < 5; i++) {
    digitalWrite(PIN_HCSR04_TRIG, LOW);
    delayMicroseconds(2);
    digitalWrite(PIN_HCSR04_TRIG, HIGH);
    delayMicroseconds(10);
    digitalWrite(PIN_HCSR04_TRIG, LOW);

    const unsigned long echo_us = pulseIn(PIN_HCSR04_ECHO, HIGH, 30000UL);
    if (echo_us > 0) {
      const float air_gap_m = 0.5f * ((float)echo_us * SPEED_OF_SOUND_M_PER_US);
#if LEVEL_SENSOR_MODE == LEVEL_SENSOR_JSNSR04T
      if (air_gap_m < ULTRASONIC_BLIND_ZONE_M) {
        delay(60);
        continue;  // inside the blind zone: not a valid echo
      }
#endif
      const float level_m = clampFloat(SENSOR_MOUNT_HEIGHT_M - air_gap_m, 0.0f, 12.0f);
      samples[valid_count++] = level_m;
    }
    delay(60);  // let the previous ping die out (the JSN-SR04T needs ~50 ms)
  }

  if (valid_count == 0) {
    return 0.0f;
  }

  // Insertion sort for deterministic median-of-N spike rejection
  for (int i = 1; i < valid_count; i++) {
    const float key = samples[i];
    int j = i - 1;
    while (j >= 0 && samples[j] > key) {
      samples[j + 1] = samples[j];
      j--;
    }
    samples[j + 1] = key;
  }
  return samples[valid_count / 2];
}

static long readHx710bRaw24Bit() {
  const unsigned long start_ms = millis();
  while (digitalRead(PIN_HX710B_DOUT) == HIGH) {
    if (millis() - start_ms > 500UL) {
      return HX710B_ZERO_OFFSET;
    }
    delay(1);
  }

  uint32_t raw = 0;
  for (int bit = 0; bit < 24; bit++) {
    digitalWrite(PIN_HX710B_SCK, HIGH);
    delayMicroseconds(2);
    raw = (raw << 1) | (digitalRead(PIN_HX710B_DOUT) ? 1UL : 0UL);
    digitalWrite(PIN_HX710B_SCK, LOW);
    delayMicroseconds(2);
  }
  // 25th clock pulse selects 10 Hz differential pressure input on HX710B
  digitalWrite(PIN_HX710B_SCK, HIGH);
  delayMicroseconds(2);
  digitalWrite(PIN_HX710B_SCK, LOW);
  delayMicroseconds(2);

  // Convert 24-bit two's complement to signed 32-bit
  if (raw & 0x800000UL) {
    raw |= 0xFF000000UL;
  }
  return (long)(int32_t)raw;
}

static float readHx710bLevelMeters() {
  long sum = 0;
  constexpr int kSamples = 4;
  for (int i = 0; i < kSamples; i++) {
    sum += readHx710bRaw24Bit();
  }
  const float avg_counts = (float)sum / (float)kSamples;
  const float level_m = (avg_counts - (float)HX710B_ZERO_OFFSET) / HX710B_COUNTS_PER_METER;
  return clampFloat(level_m, 0.0f, 12.0f);
}

static float readWaterLevelMeters() {
#if LEVEL_SENSOR_MODE == LEVEL_SENSOR_HX710B
  return readHx710bLevelMeters();
#else
  return readHcsr04pLevelMeters();
#endif
}

static float readToeMoisturePct() {
  uint32_t sum = 0;
  constexpr int kSamples = 8;
  for (int i = 0; i < kSamples; i++) {
    sum += (uint32_t)analogRead(PIN_TOE_MOISTURE_ADC);
    delay(5);
  }
  const float raw = (float)sum / (float)kSamples;
  const float span = (float)(MOISTURE_ADC_DRY - MOISTURE_ADC_WET);
  if (fabsf(span) < 1.0f) {
    return 0.0f;
  }
  const float pct = 100.0f * ((float)MOISTURE_ADC_DRY - raw) / span;
  return clampFloat(pct, 0.0f, 100.0f);
}

static int readBatteryMillivolts() {
  uint32_t mv_sum = 0;
  constexpr int kSamples = 4;
  for (int i = 0; i < kSamples; i++) {
    mv_sum += (uint32_t)analogReadMilliVolts(PIN_VBAT_ADC);
    delay(2);
  }
  const int vbat_mv = (int)lroundf(((float)mv_sum / (float)kSamples) * VBAT_DIVIDER_RATIO);
  if (vbat_mv < 2500) return 2500;
  if (vbat_mv > 5500) return 5500;
  return vbat_mv;
}

static float consumeRainfallMmHr(uint32_t elapsed_ms) {
  noInterrupts();
  const uint32_t tips = g_rain_tips;
  g_rain_tips = 0;
  interrupts();

  if (elapsed_ms == 0 || tips == 0) {
    return 0.0f;
  }
  const float dt_hr = (float)elapsed_ms / 3600000.0f;
  const float rain_mm_hr = ((float)tips * RAIN_MM_PER_TIP) / dt_hr;
  return clampFloat(rain_mm_hr, 0.0f, 300.0f);
}

// =============================================================================
// 7. Hardware-Accelerated mbedTLS HMAC-SHA256 Signing
// =============================================================================
static bool computeTelemetryHmacHex(
    const char* tank_id,
    const char* device_id,
    uint64_t seq_no,
    uint64_t ts_epoch_ms,
    double water_level_m,
    double rainfall_mm_hr,
    double toe_moisture_pct,
    const char* secret,
    char out_hex[65]) {
  char canonical[256];
  const int canonical_len = snprintf(
      canonical,
      sizeof(canonical),
      "%s|%s|%llu|%llu|%.4f|%.2f|%.2f",
      tank_id,
      device_id,
      (unsigned long long)seq_no,
      (unsigned long long)ts_epoch_ms,
      water_level_m + 0.0,
      rainfall_mm_hr + 0.0,
      toe_moisture_pct + 0.0);

  if (canonical_len <= 0 || canonical_len >= (int)sizeof(canonical)) {
    return false;
  }

  uint8_t digest[32];
  const mbedtls_md_info_t* md_info = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  if (md_info == nullptr) {
    return false;
  }

  const int rc = mbedtls_md_hmac(
      md_info,
      reinterpret_cast<const unsigned char*>(secret),
      strlen(secret),
      reinterpret_cast<const unsigned char*>(canonical),
      (size_t)canonical_len,
      digest);
  if (rc != 0) {
    return false;
  }

  for (int i = 0; i < 32; i++) {
    snprintf(&out_hex[i * 2], 3, "%02x", digest[i]);
  }
  out_hex[64] = '\0';
  return true;
}

// =============================================================================
// 8. Time, Wi-Fi & Monotonic Sequence Counter State
// =============================================================================
static Preferences g_prefs;
static TankKalmanFilter g_kalman;
static uint64_t g_seq_no = 0;
static uint32_t g_last_post_ms = 0;

static uint64_t currentEpochMs() {
  struct timeval tv{};
  if (gettimeofday(&tv, nullptr) == 0 && tv.tv_sec > 1700000000L) {
    return ((uint64_t)tv.tv_sec * 1000ULL) + ((uint64_t)tv.tv_usec / 1000ULL);
  }
  return FALLBACK_EPOCH_MS + (uint64_t)millis();
}

static void ensureWifiConnected() {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }
  Serial.printf("[WiFi] Connecting to %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  const unsigned long start_ms = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start_ms) < 15000UL) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("[WiFi] Connected, IP=%s\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println("[WiFi] Connection timeout; will retry next cycle.");
  }
}

static bool postSignedTelemetry(const char* json_payload, const char* hmac_hex) {
  HTTPClient http;

#if ELLANGA_USE_TLS
  WiFiClientSecure tls_client;
  if (ELLANGA_ROOT_CA_PEM != nullptr) {
    tls_client.setCACert(ELLANGA_ROOT_CA_PEM);
  } else {
    // Benchtop fallback ONLY; set ELLANGA_ROOT_CA_PEM in production!
    tls_client.setInsecure();
  }
  if (!http.begin(tls_client, ELLANGA_TELEMETRY_URL)) {
    Serial.println("[HTTP] Failed to initialize TLS connection");
    return false;
  }
#else
  WiFiClient plain_client;
  if (!http.begin(plain_client, ELLANGA_TELEMETRY_URL)) {
    Serial.println("[HTTP] Failed to initialize HTTP connection");
    return false;
  }
#endif

  http.setTimeout(8000);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Ellanga-Device-Id", ELLANGA_DEVICE_ID);
  http.addHeader("X-Ellanga-Signature", hmac_hex);

  const int status_code = http.POST(reinterpret_cast<const uint8_t*>(json_payload), strlen(json_payload));
  if (status_code > 0) {
    Serial.printf("[HTTP] POST %s -> %d\n", ELLANGA_TELEMETRY_URL, status_code);
    if (status_code < 200 || status_code >= 300) {
      Serial.printf("[HTTP] Response: %s\n", http.getString().c_str());
    }
  } else {
    Serial.printf("[HTTP] POST failed: %s\n", http.errorToString(status_code).c_str());
  }

  http.end();
  return (status_code >= 200 && status_code < 300);
}

// =============================================================================
// 9. Arduino Lifecycle: setup() & loop()
// =============================================================================
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n[Ellanga] ESP32-S3 Edge Tank Telemetry Node booting...");

  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);

  // Configure water-level sensor pins
  pinMode(PIN_HCSR04_TRIG, OUTPUT);
  pinMode(PIN_HCSR04_ECHO, INPUT);
  digitalWrite(PIN_HCSR04_TRIG, LOW);

  pinMode(PIN_HX710B_SCK, OUTPUT);
  pinMode(PIN_HX710B_DOUT, INPUT);
  digitalWrite(PIN_HX710B_SCK, LOW);

  // Configure 12-bit ADC attenuation for 0..3.1 V range on ADC1 channels
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_TOE_MOISTURE_ADC, ADC_11db);
  analogSetPinAttenuation(PIN_VBAT_ADC, ADC_11db);

  // Configure rain reed switch ISR
  pinMode(PIN_RAIN_REED_SWITCH, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_RAIN_REED_SWITCH), onRainTipISR, FALLING);

  // Persist boot epoch in NVS once per boot so `seq_no` stays strictly monotonic across power cycles
  // without wearing flash on every 10-second telemetry post.
  g_prefs.begin("ellanga", false);
  const uint32_t boot_count = g_prefs.getUInt("boot_cnt", 0) + 1;
  g_prefs.putUInt("boot_cnt", boot_count);
  g_prefs.end();
  g_seq_no = (uint64_t)boot_count * 100000ULL;

  ensureWifiConnected();
  configTime(0, 0, "pool.ntp.org", "time.google.com");

  g_last_post_ms = millis();
  Serial.printf(
      "[Ellanga] Ready | tank=%s device=%s boot=%lu seq_base=%llu\n",
      ELLANGA_TANK_ID,
      ELLANGA_DEVICE_ID,
      (unsigned long)boot_count,
      (unsigned long long)g_seq_no);
}

void loop() {
  const uint32_t now_ms = millis();
  const uint32_t elapsed_ms = now_ms - g_last_post_ms;
  if (elapsed_ms < POST_INTERVAL_MS) {
    delay(50);
    return;
  }
  g_last_post_ms = now_ms;

  ensureWifiConnected();
  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  // 1. Sample physical sensors
  const double water_level_m = round((double)readWaterLevelMeters() * 10000.0) / 10000.0;
  const double rainfall_mm_hr = round((double)consumeRainfallMmHr(elapsed_ms) * 100.0) / 100.0;
  const double toe_moisture_pct = round((double)readToeMoisturePct() * 100.0) / 100.0;
  const int battery_mv = readBatteryMillivolts();

  // 2. Run onboard 2-state Kinematic Kalman Filter
  const double dt_hr = (double)elapsed_ms / 3600000.0;
  const KalmanOutput kf = g_kalman.update(water_level_m, dt_hr, toe_moisture_pct);

  // 3. Advance monotonic sequence number and sample UTC epoch ms
  g_seq_no++;
  const uint64_t ts_epoch_ms = currentEpochMs();

  // 4. Sign exact canonical string with mbedTLS HMAC-SHA256
  char hmac_hex[65];
  if (!computeTelemetryHmacHex(
          ELLANGA_TANK_ID,
          ELLANGA_DEVICE_ID,
          g_seq_no,
          ts_epoch_ms,
          water_level_m,
          rainfall_mm_hr,
          toe_moisture_pct,
          ELLANGA_HMAC_SECRET,
          hmac_hex)) {
    Serial.println("[HMAC] Failed to compute HMAC-SHA256 digest");
    return;
  }

  // 5. Format exact `SignedEdgeTelemetry` JSON payload (`is_hardware: true`)
  char json_buf[512];
  const int json_len = snprintf(
      json_buf,
      sizeof(json_buf),
      "{\"tank_id\":\"%s\",\"device_id\":\"%s\",\"seq_no\":%llu,\"ts_epoch_ms\":%llu,"
      "\"water_level_m\":%.4f,\"rainfall_mm_hr\":%.2f,\"toe_moisture_pct\":%.2f,"
      "\"battery_mv\":%d,\"kalman_residual_m\":%.4f,\"is_hardware\":true,"
      "\"hmac_sha256\":\"%s\"}",
      ELLANGA_TANK_ID,
      ELLANGA_DEVICE_ID,
      (unsigned long long)g_seq_no,
      (unsigned long long)ts_epoch_ms,
      water_level_m + 0.0,
      rainfall_mm_hr + 0.0,
      toe_moisture_pct + 0.0,
      battery_mv,
      kf.residual_m + 0.0,
      hmac_hex);

  if (json_len <= 0 || json_len >= (int)sizeof(json_buf)) {
    Serial.println("[JSON] Payload buffer overflow");
    return;
  }

  Serial.printf(
      "[Telemetry] seq=%llu h=%.4fm (filt=%.4fm dh/dt=%.3fm/h r=%.4fm class=%s) rain=%.2fmm/h moist=%.2f%% vbat=%dmV\n",
      (unsigned long long)g_seq_no,
      water_level_m,
      kf.filtered_level_m,
      kf.dh_dt_m_per_hr,
      kf.residual_m,
      classificationToStr(kf.classification),
      rainfall_mm_hr,
      toe_moisture_pct,
      battery_mv);

  digitalWrite(LED_BUILTIN, HIGH);
  postSignedTelemetry(json_buf, hmac_hex);
  digitalWrite(LED_BUILTIN, LOW);
}
