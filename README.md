# Ellanga — Neuro-Symbolic Multi-Agent Digital Twin for Sri Lanka's Ancient Tank Cascades

> **Track 2: Sustainability** · DevFest Sri Lanka 2026 AI Hackathon  
> **One-line pitch:** Every village tank (*wewa* / *kulam*) in Sri Lanka's 2,000-year-old *Ellanga* cascade becomes a sovereign A2A agent paired with deterministic hydrology and Google OR-Tools CP-SAT — delivering domino-breach warnings, calibrated seepage crew triage, and 365-day *Yala* drought water sharing in Sinhala and authentic Sri Lankan Tamil, even offline.

---

## Why Ellanga Exists (Verified 2025–2026 Sri Lankan Reality)

- **Hydrological Whiplash:** Cyclone Ditwah (Nov 28, 2025; `492.2 mm` over Thirappane, `351.0 mm` 24h peak in Open-Meteo ERA5) damaged **1,599–1,777 minor irrigation tanks** nationwide (US\$4.1B total direct damage). Ten months later (Sept 2026), El Niño dropped **>80% of reservoirs below 50% capacity** (minor tanks <27%).
- **The 80-Hectare Legal Blind Spot:** Under the Agrarian Development Act No. 46 of 2000, Sri Lanka's **14,421 working minor tanks** across **1,166 cascades** are governed village-by-village by independent Farmer Organizations (*Govi Samithi*) under DAD — with >99% lacking live telemetry or cascade-coupled coordination.
- **Physics Honesty (Zero Hype):** A minor village *sorowwa* pipe (150–300 mm) discharges only `0.069–0.275 m³/s` (`2.0%–3.3%` of a 300 mm Ditwah deluge). Ellanga encodes Ponrajah (1984) physical caps directly into **OR-Tools CP-SAT** so agents **never** hallucinate impossible small-sluice flood drainage — instead switching automatically to **cascading domino-breach warning**, **Aluth Divulwewa-style seepage crew dispatch**, **gated collector pre-release**, and **365-day *Yala* *Bethma* water conservation**.

---

## Architecture (4-Column Overview)

```mermaid
flowchart LR
    subgraph L1["1. Field, Edge & Earth Observation"]
        E1["ESP32-S3 HTTPS+HMAC Node\n+ Wire-Identical Virtual Emitter\n(2-State Kinematic Kalman)"]
        E2["Farmer Mobile PWA (Dexie)\nGemini 3.8 Live (Sinhala / SL-Tamil)\n+ Offline Outbox & Local Siren"]
        E3["Open-Meteo Ditwah/Yala ERA5\nGEE Sentinel-1C/1D SAR + AlphaEarth\nCopernicus DEM GLO-90 (EPSG:32644)"]
    end

    subgraph L2["2. Security & Multi-Agent Core (ADK 2.15)"]
        S1["Model Armor + Local Firewall\n+ 4 Runtime Guards (FM-01..FM-04)"]
        S2["Gemini Decision-1 (v1beta)\nCalibrated 8-Item Seepage Rubric\n(0 Output Tokens)"]
        S3["6x Govi Samithiya A2A Agents\n(Gemini 4 Hydrogen) +\nArbitrator (Gemini 4 Neon)"]
    end

    subgraph L3["3. Wired FastMCP Deterministic Math"]
        M1["IWMI RR-48 Coupled ODE\n6-Tank Thirappane Water Balance"]
        M2["OR-Tools CP-SAT Optimizer\nDual-Regime Flood + Crew Routing\n+ Yala Bethma & <15 ms Counterfactuals"]
        M3["Mandatory HITL Engineer Gate\n(Zero Autonomous Sluice Actuation)"]
    end

    subgraph L4["4. Outputs & Verification"]
        O1["Single-Origin 4-Face PWA\n2D Hydro-Graph + 3D DEM Twin\n+ Judge Sandbox & /evals"]
        O2["SL-Tamil Lexical Safety Linter\n+ Gemini Embedding-2 (>=0.82)\n+ Gemini 3.8 Flash TTS Audio"]
        O3["SQLite WAL + Optional Firestore\nOpenTelemetry Spans + Cloud Run"]
    end

    E1 --> S1
    E2 --> S1 --> S2 --> S3
    E3 --> M1
    S3 --> M2 --> M3
    M1 --> M2
    M3 --> O1
    M3 --> O2 --> E2
    M3 --> O3
```

---

## Live Computed Evaluation Benchmarks (`evals/latest_report.json`)

Every number below is computed deterministically from real physics, real OR-Tools CP-SAT solves, and real security/linguistic test suites (run `make evals` to reproduce):

| Evaluation Suite | Metric | Baseline | **Ellanga** | Verification Proof |
| :--- | :--- | :---: | :---: | :--- |
| **Cyclone Ditwah 72h Hindcast** *(Real ERA5: 492.2 mm / 351 mm 24h peak)* | Thirappane Terminal Spill Timing | `32.08 h` | **`52.17 h` (`+20.09 h` delay)** | `packages/hydrology/ellanga_hydrology/engine.py` |
| **Cyclone Ditwah 72h Hindcast** | Terminal Spill Volume Reduced | — | **`861,800 m³` cut** | `evals/run_evals.py` |
| **Ponrajah 1984 Physics Honesty** | Minor-Tank 24h Sluice vs. Storm | Naive LLM claims drain | **`2.03%–2.80%` (Refuses futile drain)** | `packages/optimizer/ellanga_optimizer/solver.py` |
| **CP-SAT Speed & Counterfactuals** | Optimal Solve / Counterfactual Latency | — | **`23.1 ms` / `4.4 ms`** | `packages/optimizer/tests/test_optimizer.py` |
| **Yala 2026 El Niño Drought** | Water Saved (*Bethma* + OFC `68.1 ha`) | Scattered paddy | **`794,023 m³` (`426,904 m³` 30d ODE)** | `evals/latest_report.json` |
| **Yala 2026 Water Equity** | Head-vs-Tail Gini & *Kattakaduwa* Floor | `0.1752` | **`0.0659` (`-62.4%`) · `100%` floor** | `packages/optimizer/ellanga_optimizer/solver.py` |
| **Reliability & Security (32 Cases)** | `FM-01..FM-04` + Model Armor Catch Rate | Silent failures | **`32 / 32 (100.0%)` · `0` silent drops** | `apps/api/ellanga_api/security.py` |
| **Sri Lankan Tamil Safety (20 Cases)** | Indian-Tamil Drift (`ஏரி/கலிங்கல்/VAO`) | `100.0%` drift | **`0.0%` drift (`46` rewrites) · `0.994` fidelity** | `apps/api/ellanga_api/voice/lexical_guard.py` |
| **Zero-Bypass Wiring Audit** | Live FastMCP Tools & A2A v1.0 Cards | — | **`6 / 6` MCP tools · `7 / 7` AgentCards** | `apps/api/ellanga_api/mcp_server.py` |

---

## Judge Code Audit Map (Zero Mocks, Every Box Wired)

| System Layer | Exact File Path |
| :--- | :--- |
| Frozen Shared Contracts (Pydantic v2) | `packages/contracts/ellanga_contracts/models.py` |
| IWMI RR-48 Thirappane 6-Tank ODE & Ponrajah Proof | `packages/hydrology/ellanga_hydrology/engine.py` |
| Google OR-Tools CP-SAT Dual-Regime Solver & Counterfactuals | `packages/optimizer/ellanga_optimizer/solver.py` |
| Real Open-Meteo Ditwah/Yala, GEE Sentinel-1/AlphaEarth & Copernicus DEM | `pipeline/geo/` (`pipeline/geo/data/`) |
| Wired FastMCP Server (`ellanga-hydrology-mcp`, 6 Tools) | `apps/api/ellanga_api/mcp_server.py` |
| Google ADK 2.15 + A2A v1.0 6-Tank Mesh & Arbitrator | `apps/api/ellanga_api/agents/cascade_mesh.py` |
| Model Armor & 4 Live Runtime Reliability Guards (`FM-01..FM-04`) | `apps/api/ellanga_api/security.py` |
| `gemini-decision-1` Seepage Rubric, `gemini-3.8-live`, `gemini-3.8-flash-tts`, SL-Tamil Linter | `apps/api/ellanga_api/voice/` |
| Signed HMAC-SHA256 Telemetry, 2-State Kalman Filter & ESP32-S3 Sketch | `apps/api/ellanga_api/edge/telemetry.py`, `firmware/esp32_tank_node/esp32_tank_node.ino` |
| Single-Origin FastAPI + SSE + SPA Server | `apps/api/ellanga_api/main.py` |
| 4-Face React 19 PWA + Dexie Offline + 2D Hydro-Graph + 3D Three.js DEM | `apps/web/src/` (`apps/web/src/spatial/`) |
| Automated Benchmark Harness & Static Anti-Mock / Secret CI Gate | `evals/run_evals.py`, `scripts/verify_no_mocks.py`, `.github/workflows/ci.yml` |
| Docker, Optional Offline `Ollama` (`gemma4:e2b`) Profile & Cloud Run + WIF | `Dockerfile`, `docker-compose.yml`, `infra/gcp/` |

---

## Quick Start (Zero-Login Local or Docker)

### 1. Local Development (Python 3.12 + `uv` + `pnpm`)
```bash
cp .env.example .env            # Optional: add GEMINI_API_KEY (app runs deterministically offline too!)
make bootstrap                  # Installs uv workspace + apps/web deps
make dev                        # FastAPI :8000 + Vite PWA :5173
```

### 2. Single-Origin Production Container (`http://localhost:8080`)
```bash
docker compose up --build
# Optional: include local Ollama Gemma 4 E2B village-gateway container
docker compose --profile offline-gateway up --build
```

### 3. Run All Verification Gates (Anti-Mock, Lint, Tests, Typecheck, Evals)
```bash
make verify-all
make evals
```

### 4. Deploy to Google Cloud Run (Gen2, `asia-south1`)
See `infra/gcp/README.md` for Workload Identity Federation (`infra/gcp/setup_wif.sh`) and one-command Cloud Run deployment (`infra/gcp/deploy_cloud_run.sh`).

---

## Responsible AI & What's Next
- **Hard Human-in-the-Loop Lock:** Every CP-SAT sluice plan remains `PENDING_HUMAN_APPROVAL` until an authorized Irrigation/DAD engineer or *Govi Samithiya* representative signs off; urgent breach warnings still dispatch immediately with HMAC-SHA256 integrity hashes.
- **Model Armor & Prompt-Injection Defense:** All citizen voice/text inputs pass prompt-injection & actuator-override inspection before reaching any agent; LLMs never hold direct actuator authority.
- **Linguistic Equity:** Equal Sinhala (*Kathika*) and Sri Lankan Tamil (`குளம்`, `வான்`, `மதகு`, `கிராம உத்தியோகத்தர்`) validation preventing Indian-Tamil lexical drift and enforcing `<=20 s` emergency comprehension budgets.
- **Minimal Personal Data (PDPA Jan 1, 2027 Ready):** Zero raw citizen PII is stored in telemetry or cascade snapshots; opt-in phone routing is decoupled from public cascade hydrology.
- **Next Steps:** Shadow-mode pilot on Thirappane Cascade with the Department of Agrarian Development (DAD), CRIWMP Cascade Management Committees (TCMCs), and IWMI Colombo validation.

## AI Tools Used to Build
- **Google Antigravity** (agent-first multi-agent orchestration, planning, parallel implementation, and verification)
- **Google Gemini API & SDKs** (`gemini-4-hydrogen`, `gemini-4-neon`, `gemini-decision-1`, `gemini-3.8-live`, `gemini-3.8-flash-tts`, `gemini-embedding-2`, `google-adk`, `gemma4:e2b` optional offline gateway)
