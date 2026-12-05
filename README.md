# Ellanga — flood warnings and fair water sharing for Sri Lanka's village tank cascades

> DevFest Sri Lanka 2026 AI Hackathon · Track 2: Sustainability
>
> **Live app:** https://ellanga-vqnlbkvnjq-el.a.run.app · **Agent card (A2A):** `/.well-known/agent-card.json` · **MCP:** `/mcp/`
> · **User guide:** [docs/USER_GUIDE.md](docs/USER_GUIDE.md)

Sri Lanka's dry zone runs on thousands of small village tanks (*wewa* in Sinhala, *kulam* in Tamil) linked into
cascades: water spilling from one tank feeds the next. The system is centuries old and recognised by the FAO as a
Globally Important Agricultural Heritage System. It is also coordinated village by village, so in a cyclone each
tank fills and spills on its own, and in a drought each farmer society plants on its own.

Ellanga puts the whole basin around Anuradhapura on one screen, in 2D and on Google's photorealistic 3D map:
**249 real tanks** from OpenStreetMap, drainage paths traced with **Google Earth Engine**, starting levels read from
**Sentinel-1 radar**, real hourly rainfall, a water model of every tank, and an optimiser that plans each cascade
within each tank's physical limits. Gemini explains the plan, writes spoken alerts in Sinhala, Tamil and English,
triages field reports and photos, and answers questions using tools over the same data. A signed water-level sensor
reports live. An engineer approves every plan; Ellanga never operates a gate.

![The basin on Google satellite imagery during the Cyclone Ditwah replay](docs/img/map.jpg)

## What it shows

| | Cyclone Ditwah, November 2025 (hindcast) | Yala drought, August–September 2026 |
|---|---|---|
| Input | Real hourly ERA5 rain; heaviest 24 h over the basin **347 mm**. Starting levels from the Sentinel-1 pass of 14 Nov 2025, run forward on 234 h of real rain | Real ERA5 rain and evaporation; starting levels from the Sentinel-1 pass of 31 Jul 2026 |
| When to act | The **archived 2-day forecast** (not the rain that later fell) triggers the plan **23 h before** heavy rain | Before planting |
| Plan | Open **23 gated tanks** early; warn villages below small tanks, whose sluices cannot drain a cyclone | Bethma shares and other field crops; daily sluice turns that follow the falling level |
| Result | **Median 60 h** of warning before a tank comes close to its bund top (shortest 49 h, for 24 of the 25 tanks that reach danger; 1 is already in danger before the forecast warning). **13.0 million m³** less water leaves the basin (about 2% of the storm's outflow: gates cannot hold a cyclone, so warnings matter most). No tank is left worse off | **6,356 ha** harvested (3,093 ha of other field crops) against **3,341 ha** of paddy when each society plans conventionally, while releasing **less** water (33.7 vs 40.3 million m³). Planting with no plan harvests **136 of 6,488 ha** as 214 tanks run dry |
| Checked against satellites | After the storm, the model and the Sentinel-1 pass of 2 Dec 2025 agree on which tanks were full for **159 of 194** radar-sized tanks | |

Every number above is produced by the code in this repository and checked by `make evals`
(**24 of 24 checks pass**, including Gemini grounding on Vertex AI; see [evals/report.json](evals/report.json)).

## The app

- **Map** — every tank on Google satellite imagery, coloured by status hour by hour: rain falling as heavily as it
  did, water moving along the measured drainage paths where tanks spill, red pulses on tanks in danger, *with plan /
  without coordination* comparison, a Gemini situation brief and the live Weather API forecast.
- **3D** — the same basin on Google's photorealistic 3D map: each tank a column whose height is how full it is and
  whose colour is its risk; fly to any tank, orbit a cascade.
- **Tank panel** — level with and without the plan, buildings downstream (Google Open Buildings), where the starting
  level came from, a **cascade profile** showing the tanks its water reaches next, Sentinel-1 and Sentinel-2 water
  history, and a spoken warning in three languages.
- **Plan & approve** — each cascade's CP-SAT plan in plain language, a profile of the cascade over time, a Gemini
  explanation on request, and a named approval recorded in Firestore.
- **Field app** (phone-first PWA) — report seepage or damage with text, voice and a photo. Reports are saved with no
  signal and sent when signal returns; each gets an urgency score and advice.
- **How it works** — why these two replays, the radar check, data sources, live Google AI status, agent endpoints,
  the **live tank sensor**, safety checks visitors can try, and every automatic check.
- **Ask Ellanga** — a Google ADK agent with seven tools over the basin data and the live forecast, in three languages.
- **Guided tour** — an 18-step presenter mode across every screen (arrow keys or a clicker, optional auto-play).

The interface is fully trilingual (English, සිංහල, தமிழ்), works in light and dark, and is laid out for phones.

![The basin on Google's photorealistic 3D map: each tank a column as tall as it is full, coloured by risk](docs/img/3d.jpg)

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
| **Google Earth Engine** | MERIT Hydro flow tracing (which tank drains into which), Copernicus GLO-30 elevation, Sentinel-1 radar and Sentinel-2 (Cloud Score+) water history and starting levels, Google Open Buildings downstream, JRC water history, Dynamic World land cover |
| **Google Maps JavaScript API** | Satellite basemap, tank outlines, labels and live markers (`@vis.gl/react-google-maps`) |
| **Photorealistic 3D Maps** (Maps JavaScript API) | The 3D basin: extruded tank columns, drainage paths, camera fly-to and orbit |
| **Google Maps Platform Weather API** | Live 10-day hourly rainfall forecast (used by the assistant, the map and the flood trigger) |
| **OR-Tools CP-SAT** | Per-cascade flood and drought plans within sluice, drawdown, dead-storage and downstream-safety limits |
| **Cloud Run**, **Cloud Build**, **Artifact Registry** | One container serving the web app, API, A2A and MCP; plans precomputed at build time |
| **Secret Manager**, **Firestore** | Keys at runtime; durable approvals, field reports and sensor readings |

## How it works

```
OpenStreetMap ─┐                                   ┌─ Gemini on Vertex AI (briefs, alerts + voice,
GeoNames ──────┤   pipeline/basin   ┌─ hydrology ─┐ │  explanations, triage) ─ grounded in model facts
Open-Meteo ────┼─▶ registry.json ──▶│  engine     ├─┼─ ADK agent ─ A2A /a2a  ·  MCP /mcp
Earth Engine ──┘   satellite.json   │  CP-SAT     │ │
                   (249 tanks)      └─ baselines ─┘ └─ FastAPI ─▶ React PWA (2D/3D map, plan, field, lab, tour)
ESP32 sensor ── HMAC-signed ── /api/edge/telemetry ─┘   plans cached by data + code fingerprint   Cloud Run · Firestore
```

- **Data** (`pipeline/basin`): OpenStreetMap tank polygons; Earth Engine traces each tank's outlet down MERIT Hydro
  flow directions to the next tank that can take its water (at least a quarter of its size), measures elevation,
  buildings downstream, land cover and every Sentinel-1/2 observation. A full run takes about 7 minutes and
  3.6 EECU-hours.
- **Water model** (`packages/hydrology`): every tank's balance hour by hour — rain on the water surface, catchment
  runoff (SCS curve number with antecedent moisture), spill from upstream tanks, sluice releases and return flow,
  evaporation and seepage. Spill uses the exact solution of weir recession. Each replay starts from the last radar
  pass before it (water area over the tank's largest radar-seen extent outside the replay window) and runs forward
  on the real rain up to the replay's start. The water books balance to within about 10⁻⁶ m³.
- **Optimiser** (`packages/optimizer`): CP-SAT per cascade. Floods: a release may never leave a downstream tank worse
  off than doing nothing. Drought: every tank gets at least a quarter of its command area when its water allows,
  then the water grows as many hectares as possible, with the season's evaporation and seepage counted. The same
  inputs always give the same plan.
- **Planning** (`apps/api/ellanga_api/basin`): the flood plan opens gated tanks from the forecast trigger until the
  storm passes; the drought plan is simulated with sluice turns that follow each tank's level, against two baselines.
  Harvest follows the FAO-33 yield response to the water delivered.
- **AI layer** (`apps/api/ellanga_api/ai`): every prompt gets only facts computed by the model; outputs are
  structured, cached by prompt, capped per day and rate-limited per visitor. Tamil output passes a Sri Lankan Tamil
  linter that rewrites Indian Tamil vocabulary (ஏரி → குளம்).
- **Sensor** (`firmware/`, `scripts/edge_simulator.py`): an ESP32 water-level node signs each reading
  (HMAC-SHA256, rising sequence numbers); the server rejects forgeries and replays and filters the level (Kalman).

## Honest about the data

| Measured or observed | Estimated | Known limits |
| --- | --- | --- |
| Tank outlines and areas (OpenStreetMap), drainage paths (MERIT Hydro via Earth Engine), elevation (GLO-30), buildings downstream (Open Buildings), starting levels (Sentinel-1), hourly rain and evaporation (ERA5), archived and live forecasts | Depth, capacity, sluice size, spillway width and command area, from each tank's area with published size rules | Before the heavy rain the model is wetter than radar shows (26 Nov 2025: most tanks full in the model, 85% of full extent on radar). Radar misses water under floating plants; tanks under 4 ha take the median of the tanks radar can see. Sinhala and Tamil interface text is a Gemini translation awaiting native review |

The sensor node is a bench-tested prototype; the server path is live. Field trials on a real tank are the next step.

## Responsible AI

- **People decide.** Plans are advice; approvals carry a name and the data version. No gate is operated by software.
- **Grounded numbers.** Briefs and explanations receive only model facts; an eval traces every number Gemini writes
  back to those facts (11 of 11 in both briefs in the last run).
- **Language safety.** Sinhala script checks and a Sri Lankan Tamil lexical linter on everything Gemini writes in Tamil.
- **Prompt-injection firewall** in English, Sinhala and Tamil in front of every free-text input (Model Armor can be
  switched on for production), per-visitor rate limits and a daily AI budget.
- **Says when AI is unavailable** instead of inventing an answer; the field app keeps working offline with fixed rules.
- **Honest numbers.** Tanks already in danger before the forecast warning are counted, not hidden; the radar check
  and the model's known limits are on the How it works page.
- **Minimal personal data.** Field reports store the tank, the text and the assessment; no names or phone numbers.

## Run it

```bash
make bootstrap                 # uv + pnpm installs
cp .env.example .env           # optional keys; the app runs without them (AI features then say they are off)
make dev                       # API on :8000, web app on :5173
make check                     # secret/mock scan, lint, types, 67 tests
make evals                     # physics, planning, satellite, data and safety checks -> evals/report.json
make sensor-sim                # signed water-level readings, exactly like the ESP32 node
docker compose up --build      # the judges' container on http://localhost:8080
GCP_PROJECT_ID=... make deploy # Cloud Build + Cloud Run (infra/gcp/deploy.sh)
```

Environment (all optional): `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION=global`
(Gemini on Vertex AI with Application Default Credentials), `GEMINI_API_KEY` (Decisions API),
`GOOGLE_MAPS_BROWSER_KEY`, `GOOGLE_WEATHER_API_KEY`, `EDGE_HMAC_SECRET`.

Rebuild the data with `make data` (OpenStreetMap, GeoNames, Open-Meteo and Earth Engine). Regenerate Sinhala and
Tamil UI text with `make translate`. The full manual is [docs/USER_GUIDE.md](docs/USER_GUIDE.md); the finals script
is [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

## Repository

```
apps/api/ellanga_api/   FastAPI: basin service and planning, AI layer (Gemini, ADK, A2A), MCP server, sensor routes
apps/web/               React 19 + TypeScript + Vite PWA (2D/3D map, plan, field app, lab, assistant, tour)
packages/hydrology/     water-balance engine, tank physics, radar starting levels
packages/optimizer/     OR-Tools CP-SAT cascade planner
packages/contracts/     shared Pydantic models
pipeline/basin/         data pipeline -> registry.json, satellite.json (Earth Engine step included)
evals/                  evaluation suite and report
firmware/               ESP32-S3 water-level node and hardware guide
scripts/                sensor simulator, UI translation, secret/mock scan
infra/gcp/              Cloud Run deploy script
docs/                   user guide, demo script, submission checklist
```

## Data credits

Tank outlines © OpenStreetMap contributors (ODbL). Place names: GeoNames (CC BY 4.0). Weather: Open-Meteo
(CC BY 4.0), ERA5 reanalysis from the Copernicus Climate Change Service. Earth Engine datasets: MERIT Hydro,
Copernicus GLO-30 DEM, Copernicus Sentinel-1 and Sentinel-2 (with Cloud Score+), Google Open Buildings v3, JRC Global
Surface Water, Dynamic World. Basemap, 3D map and forecast: Google Maps Platform.

## AI tools used to build

<!-- Team: list the AI coding assistants you used (the hackathon asks for this). -->
