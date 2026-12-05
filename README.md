# Ellanga — flood warnings and fair water sharing for Sri Lanka's village tank cascades

> DevFest Sri Lanka 2026 AI Hackathon · Track 2: Sustainability
>
> **Live app:** https://ellanga-vqnlbkvnjq-el.a.run.app · **Agent card (A2A):** `/.well-known/agent-card.json` · **MCP:** `/mcp/`

Sri Lanka's dry zone runs on thousands of small village tanks (*wewa* in Sinhala, *kulam* in Tamil) linked into
cascades: water spilling from one tank feeds the next. The system is centuries old and recognised by the FAO as a
Globally Important Agricultural Heritage System. It is also coordinated village by village, so in a cyclone each
tank fills and spills on its own, and in a drought each farmer society plants on its own.

Ellanga puts the whole basin around Anuradhapura on one screen: **249 real tanks** mapped from OpenStreetMap, real
hourly rainfall, a water model of every tank, and an optimiser that plans each cascade within each tank's physical
limits. Gemini explains the plan, writes spoken alerts in Sinhala, Tamil and English, triages field reports and photos,
and answers questions using tools over the same data. An engineer approves every plan; Ellanga never operates a gate.

![The basin on Google satellite imagery during the Cyclone Ditwah replay](docs/img/map.jpg)

## What it shows

| | Cyclone Ditwah, November 2025 (hindcast) | Yala drought, August–September 2026 |
|---|---|---|
| Input | Real hourly ERA5 rain; heaviest 24 h over the basin **347 mm** | Real ERA5 rain and evaporation, tank levels at season start |
| When to act | The **archived 2-day forecast** (not the rain that later fell) triggers the plan **23 h before** heavy rain | Before planting |
| Plan | Open **23 gated tanks** early; warn villages below small tanks, whose sluices cannot drain a cyclone | Bethma blocks and other field crops; daily sluice turns that follow the falling level |
| Result | **Median 60 h** of warning before a tank comes close to its bund top (shortest 50 h); **12.9 million m³** less water leaves the basin; no tank is left worse off | **5,200 ha** can be grown (mostly other field crops) with about the same water that grows **1,173 ha** of paddy when each society plans conventionally; planting with no plan harvests **118 of 4,134 ha** as 202 tanks run dry |

Every number above is produced by the code in this repository and checked by `make evals`
(**22 of 22 checks pass**, see [evals/report.json](evals/report.json)).

## The app

- **Map** — every tank on Google satellite imagery, coloured by status hour by hour, with a time slider over the real
  rainfall, *with plan / without coordination* comparison, a Gemini situation brief, and a guided tour.
- **Plan & approve** — each cascade's CP-SAT plan in plain language, the outcome for every tank, a Gemini explanation
  on request, and a named approval that is recorded (Firestore on Cloud Run).
- **Field app** (phone-first PWA) — report seepage or damage at a tank with text, voice dictation and a photo. Reports
  are saved on the phone with no signal and sent when signal returns. Each report gets an urgency score and advice.
- **How it works** — data sources, live Google AI status, how the comparisons are made, known limits, agent endpoints,
  and safety checks visitors can try.
- **Ask Ellanga** — a Google ADK agent with seven tools over the basin data and the live forecast, in three languages.

The interface is fully trilingual (English, සිංහල, தமிழ்), works in light and dark, and is laid out for phones.

| Plan & approve | Field app | Tamil, dark mode |
|---|---|---|
| ![Plan](docs/img/plan.png) | ![Field app](docs/img/field.png) | ![Tank in Tamil](docs/img/tank-ta.png) |

## Google technology

| Technology | What it does in Ellanga |
|---|---|
| **Gemini 4 Hydrogen** on **Vertex AI** | Spoken village alerts, plan explanations, multimodal field-report triage (photo + text), the assistant |
| **Gemini 4 Neon** on Vertex AI | Situation briefs written only from the model's numbers (checked by an eval) |
| **Gemini 3.8 Flash TTS** | Alerts read aloud in Sinhala, Tamil and English |
| **Gemini Decisions API** (`gemini-decision-1`) | First choice for calibrated bund-safety triage; when it is unavailable the app says so and uses Hydrogen, then fixed offline rules |
| **Agent Development Kit (ADK)** | The *Ask Ellanga* agent: tool use over the basin model and forecast, per-visitor sessions, budget callbacks |
| **A2A protocol** | The same agent published for other agents (JSON-RPC, agent card at `/.well-known/agent-card.json`) |
| **MCP** | The basin tools published as an MCP server at `/mcp/` for any MCP client |
| **Google Maps JavaScript API** | Satellite basemap, tank outlines and labels (`@vis.gl/react-google-maps`) |
| **Google Maps Platform Weather API** | Live 10-day hourly rainfall forecast for the basin (used by the assistant and the map) |
| **OR-Tools CP-SAT** | Per-cascade flood and drought plans within sluice, drawdown, dead-storage and downstream-safety limits |
| **Cloud Run**, **Cloud Build**, **Artifact Registry** | One container serving the web app, API, A2A and MCP; plans precomputed at build time |
| **Secret Manager**, **Firestore** | API keys at runtime; durable approvals and field reports |
| **Earth Engine** | Pipeline step ready (MERIT Hydro flow tracing, JRC water history, Open Buildings, Sentinel-1/2); not yet run, see limits |

## How it works

```
OpenStreetMap ─┐                                   ┌─ Gemini on Vertex AI (briefs, alerts + voice,
GeoNames ──────┤   pipeline/basin   ┌─ hydrology ─┐ │  explanations, triage) ─ grounded in model facts
Open-Meteo ────┼─▶ registry.json ──▶│  engine     ├─┼─ ADK agent ─ A2A /a2a  ·  MCP /mcp
Copernicus DEM ┤   (249 tanks,      │  CP-SAT     │ │
(Earth Engine) ┘    18 groups)      └─ baselines ─┘ └─ FastAPI ─▶ React PWA (map, plan, field, lab)
                                     plans cached by data + code fingerprint        Cloud Run · Firestore
```

- **Water model** (`packages/hydrology`): every tank's balance hour by hour — rain on the water surface, catchment
  runoff (SCS curve number with antecedent moisture), spill from upstream tanks, sluice releases and return flow,
  evaporation and seepage. Spill uses the exact solution of weir recession, so small tanks with wide spillways stay
  stable at any time step. The water books balance to within 10⁻⁷ m³.
- **Optimiser** (`packages/optimizer`): CP-SAT per cascade. A release may never leave a downstream tank worse off than
  doing nothing. The deterministic work limit means the same inputs always give the same plan.
- **Planning** (`apps/api/ellanga_api/basin`): the flood plan opens gated tanks from the forecast trigger until the storm
  passes; the drought plan comes from CP-SAT Bethma shares and crop choices, then is simulated with sluice turns that
  follow each tank's level, against two baselines. Harvest follows the FAO-33 yield response to the water delivered.
- **AI layer** (`apps/api/ellanga_api/ai`): every prompt gets only facts computed by the model; outputs are structured
  (JSON schemas), cached by prompt, capped per day, and rate-limited per visitor. Tamil output passes a Sri Lankan Tamil
  linter that rewrites Indian Tamil vocabulary (ஏரி → குளம்).

## Honest about the data

| Measured or observed | Estimated | Provisional |
|---|---|---|
| Tank outlines and areas (OpenStreetMap), village names (GeoNames), hourly rain and evaporation (ERA5), archived forecasts, live forecast (Weather API), point elevations (Copernicus) | Depth, capacity, sluice size and spillway width, from each tank's area with published size rules | Which tank drains into which (nearest lower tank within 4 km that is at least a quarter of its size) until Earth Engine flow tracing runs |

Known limits are shown in the app: tank geometry below the water line is estimated, building counts below each tank
need Google Open Buildings through Earth Engine, and the Sinhala and Tamil interface text is a Gemini translation
awaiting native review.

## Responsible AI

- **People decide.** Plans are advice; approvals carry a name and the data version. No gate is operated by software.
- **Grounded numbers.** Briefs and explanations receive only model facts; an eval traces every number Gemini writes
  back to those facts (13 of 13 and 7 of 7 in the last run).
- **Language safety.** Sinhala script checks and a Sri Lankan Tamil lexical linter on everything Gemini writes in Tamil.
- **Prompt-injection firewall** in English, Sinhala and Tamil in front of every free-text input (Model Armor can be
  switched on for production), per-visitor rate limits and a daily AI budget.
- **Says when AI is unavailable** instead of inventing an answer; the field app keeps working offline with fixed rules.
- **Minimal personal data.** Field reports store the tank, the text and the assessment; no names or phone numbers.

## Run it

```bash
make bootstrap                 # uv + pnpm installs
cp .env.example .env           # optional keys; the app runs without them (AI features then say they are off)
make dev                       # API on :8000, web app on :5173
make check                     # secret/mock scan, lint, types, 63 tests
make evals                     # physics, planning, data and safety checks -> evals/report.json
docker compose up --build      # the judges' container on http://localhost:8080
GCP_PROJECT_ID=... make deploy # Cloud Build + Cloud Run (infra/gcp/deploy.sh)
```

Environment (all optional): `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION=global`
(Gemini on Vertex AI with Application Default Credentials), `GEMINI_API_KEY` (Decisions API),
`GOOGLE_MAPS_BROWSER_KEY`, `GOOGLE_WEATHER_API_KEY`, `EE_PROJECT`.

Rebuild the data with `make data` (OpenStreetMap, GeoNames, Open-Meteo; the Earth Engine step runs when the project
is registered for Earth Engine). Regenerate Sinhala and Tamil UI text with `make translate`.

## Repository

```
apps/api/ellanga_api/   FastAPI: basin service and planning, AI layer (Gemini, ADK, A2A), MCP server, routes
apps/web/               React 19 + TypeScript + Vite PWA (map, plan, field app, lab, assistant, tour)
packages/hydrology/     water-balance engine and tank physics
packages/optimizer/     OR-Tools CP-SAT cascade planner
packages/contracts/     shared Pydantic models
pipeline/basin/         data pipeline -> pipeline/basin/data/registry.json
evals/                  evaluation suite and report
firmware/               ESP32-S3 water-level node (HMAC-signed telemetry to /api/edge/telemetry)
infra/gcp/              Cloud Run deploy script
```

## Data credits

Tank outlines © OpenStreetMap contributors (ODbL). Place names: GeoNames (CC BY 4.0). Weather: Open-Meteo
(CC BY 4.0), ERA5 reanalysis from the Copernicus Climate Change Service. Elevation: Copernicus DEM GLO-90 via Open-Meteo.
Basemap and forecast: Google Maps Platform.

## AI tools used to build

<!-- Team: list the AI coding assistants you used (the hackathon asks for this). -->
