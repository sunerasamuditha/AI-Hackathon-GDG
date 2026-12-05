# Ellanga user guide

Ellanga is a digital twin of 249 real village tanks around Anuradhapura. It shows how water moves through
the tank cascades during a cyclone and during a drought, plans what each tank should do within its physical
limits, and helps people act on it: warnings in Sinhala, Tamil and English, plans an engineer approves, and
field reports that work without signal.

This guide covers everything from first use to the technical details. Part 1 explains the ideas, Part 2 walks
through every screen, Part 3 gives step-by-step recipes, Part 4 explains every number, and Part 5 is the
technical reference.

**Live app:** https://ellanga-vqnlbkvnjq-el.a.run.app

---

## Quick start (five minutes)

1. Open the live app. You land on the **Map** with the Cyclone Ditwah replay at its first hour.
2. Press **Guided tour** in the top bar. Use **→** (or Page Down) to move, **←** to go back, **Esc** to leave.
   The tour visits every screen and sets each scene for you.
3. After the tour, press **▶** on the time bar to replay the storm yourself. Watch the rain, the water flowing
   between tanks and the red pulses where tanks come close to their bund top.
4. Click any tank (on the map or in the list) to open its panel. Try **Send a warning** in Sinhala, then
   **Listen**.
5. Switch to **3D** (top right of the map), press **Orbit**, and change language with **EN / සිං / த**.

---

## Part 1 — The ideas behind Ellanga

### Village tank cascades

Sri Lanka's dry zone has thousands of small reservoirs called tanks (*wewa* in Sinhala, *kulam* in Tamil).
They sit in chains along shallow valleys: when one tank is full, water flows over its spillway and down the
valley into the next tank. A chain like this is a **cascade**. The system is centuries old and is recognised
by the FAO as a Globally Important Agricultural Heritage System.

| Word | Meaning |
| --- | --- |
| Bund (වැව් බැම්ම / குளக்கட்டு) | The earth dam that holds the water |
| Spillway (වාන / வான்) | The low point where a full tank overflows; small tanks have no gate on it |
| Sluice (සොරොව්ව / மதகு) | The pipe through the bund that releases water to the fields; it opens in "notches" |
| Full supply level (FSL) | The water level at which the tank starts to spill |
| Freeboard | The height between the water and the top of the bund; when it gets small, the bund is in danger |
| Gated tank | A larger tank whose sluice and spillway can release a lot of water on purpose |
| Maha / Yala | The wet season (October–March) and the dry season (April–September) |
| Bethma | The traditional dry-season rule: everyone farms a share of the land closest to the tank, so scarce water reaches every family |
| OFC (other field crops) | Mung bean, groundnut, sesame and similar crops that need about a third of paddy's water |

### Two problems, one tool

Tanks exist for two jobs: to catch monsoon rain and to carry water through the dry season. Both go wrong
when each tank acts alone:

- **Floods:** in a cyclone every tank fills and spills on its own. Small tanks have sluices far too small to
  drain a cyclone, so lowering them is not possible; what helps is opening the large gated tanks early to make
  room, and warning the villages below the small tanks in time.
- **Droughts:** each farmer society decides on its own what to plant. Too much paddy dries tanks out before
  the crop is finished.

### Why a cyclone and a drought?

Ellanga replays two real events so you can see whether coordination would have helped:

- **Cyclone Ditwah, November 2025:** the most recent disaster in the area. The replay uses the real hourly rain
  and, to decide when to act, only the forecast that existed at the time (archived). No hindsight.
- **Yala drought, August–September 2026:** sixty-one dry days with real rain and evaporation.

**Live mode** (the first choice in the scenario list) runs the same model on today: every tank's level is estimated
from the latest Sentinel-1 radar pass and the rain since, then the Google Weather forecast carries it ten days
ahead, and the flood plan starts by itself if heavy rain is forecast. It is never more than three hours old: opening
Live mode rebuilds it in a few seconds when it is older.

### Why a simulation?

Most village tanks have no gauge. Nobody measures their level every hour. Ellanga's water model is the
"twin": it estimates every tank's level, hour by hour, from rain, terrain, the tank's size and satellite radar.
Satellite passes and a sensor on the tank correct it. Every number the model can't measure is labelled as
estimated (see the **Details** tab of any tank).

### Where the data comes from

| What | Source | Measured or estimated |
| --- | --- | --- |
| Tank outlines and areas | OpenStreetMap | Measured |
| Which tank drains into which | MERIT Hydro flow directions, traced in Google Earth Engine | Measured (90 m terrain) |
| Water-surface elevation | Copernicus GLO-30 elevation, in Earth Engine | Measured |
| Starting water levels | Sentinel-1 radar water area (Earth Engine), then the model runs forward on real rain | Observed, then modelled |
| Rain and evaporation | ERA5 reanalysis (Open-Meteo), hourly | Measured |
| Forecast at the time of the storm | Open-Meteo Previous Runs (archived forecasts) | Measured |
| Today's forecast | Google Maps Platform Weather API | Live |
| Buildings below each tank | Google Open Buildings (Earth Engine), 3 km corridor along the flow path | Measured |
| 40-year water history, land cover | JRC Global Surface Water, Dynamic World (Earth Engine) | Measured |
| Depth, capacity, sluice size, spillway width, command area | Rules from each tank's size | Estimated |

---

## Part 2 — Every screen, A to Z

### The top bar

- **Ellanga** (logo) returns to the map.
- **Map · Plan & approve · Field app · How it works**: the four pages. On a phone they are in the **☰** menu.
- **Guided tour**: starts the presenter-mode tour from any page.
- **EN / සිං / த**: language. The whole interface changes; tank names switch to their Sinhala or Tamil forms.
- **☾ / ☀**: dark or light.
- **Ask Ellanga**: opens the assistant.

### Map page

**Left panel (on a phone: the sheet at the bottom)**

- **Scenario**: *Live · today and the next 10 days*, Cyclone Ditwah (Nov 2025) or Yala drought (Aug–Sep 2026). The
  line under it says what it is; for Live mode it names the radar pass, the forecast source and when it was updated.
- **With Ellanga plan / Without coordination**: switches every number, colour and chart between the plan and
  what happens when each tank acts alone.
- **What's happening**: a short situation brief written by Gemini 4 Neon from the model's numbers only. "Written
  by Gemini from the model's numbers" means an automatic check traces every number in it back to the model.
- **KPI tiles**: the headline numbers for the current scenario (see Part 4).
- **Live forecast · next 10 days**: daily rain bars from the Google Weather API (red bars would mean a day at
  or above the flood trigger), the rain expected in the next 3 days, and whether the flood plan would start.
- **Needs attention now**: tanks at warning or critical level at this hour, most serious first.
- **249 tanks**: search by name in any language or by village; filter **All / Need attention / Large tanks**.

**On the map**

- Tank outlines are coloured by status at this hour: green normal, yellow watch (spilling or nearly full),
  orange warning (within 50 cm of the bund top), red critical (within 25 cm, or serious seepage). In the
  drought the colours mean enough water → running low → nearly dry → dry.
- **Blue lines** are drainage paths traced with Earth Engine. Where a tank is spilling at this hour, its path
  shows **moving dashes**, thicker for more water.
- **Red pulses** mark tanks at critical level.
- **Rain** falls over the map as heavily as it rained over the basin in that hour of the replay.
- **Live sensor** badges appear on any tank with a sensor reading in the last 10 minutes.
- Hover a tank for its name and level; click it to open its panel.

**Map tools (top right)**

- **2D / 3D** switches between the satellite map and Google's photorealistic 3D map.
- **Layers (≡)**: base map (Satellite, Terrain, Roads), drainage paths on or off, rain animation on or off.

**3D view**

Every tank is a column on Google's 3D map: its height is how full the tank is, its colour is its risk.
Drainage paths glow where water is spilling. **Orbit** circles the selected tank (or the whole basin);
**Whole basin** flies back to the overview. Click a column or a label to open that tank. Drag to rotate, scroll
to zoom.

**Live mode on the map**

- The time bar starts at **Now** (red pill) and runs ten days ahead; the bars are the forecast rain.
- The tiles show tanks at critical level and on warning at the chosen hour, the heaviest 24 hours in the forecast,
  whether the **flood plan** is off or when it starts, and the rain since the radar pass.
- Open any tank: its **Starting level** line says which radar pass it came from.

**Time bar (bottom)**

- **▶ / ❚❚** plays or pauses the replay (3-hour steps in the cyclone, daily in the drought).
- The bars are the basin's rain. The **teal line** is when the archived forecast triggered the plan; the **red
  line** is when heavy rain began.
- Drag the slider to any moment.

### Tank panel

Opens when you click a tank. **✕** closes it.

**Header:** names in the three languages, status, size class (small village tank, medium tank with gates,
large reservoir) and area.

**Now**
- Tiles: how full it is now; the lowest margin below the bund top; when it reaches critical level (or "never");
  the warning time from the forecast trigger; buildings downstream. A tank already in danger before the
  forecast warning says so instead of showing a warning time.
- **How full, over the scenario**: with plan and without, with a dashed line at the current hour.
- **Starting level**: where the replay's starting level came from (the Sentinel-1 pass, the median of radar
  tanks for tanks too small for radar, or an assumption when there is no satellite data).
- **Live sensor** (only when a sensor has reported for this tank): filtered level, trend, device.
- **Where its water goes**: a side view of this tank and the tanks downstream at their real elevations, filled
  to their level at this hour, with water running on to the next one when it spills. Click a basin to open
  that tank.
- **Send a warning**: choose සිංහල, தமிழ் or English and press the button. Gemini writes a short village
  warning from this tank's facts; Tamil passes the Sri Lankan Tamil check; **Listen** plays it (Gemini text to
  speech).

**Plan** — what the plan asks of this tank: open the gate to notch n of N, warn the village (small tanks), or
the Bethma share in the drought; any field crew task; the optimiser's status.

**History** — **Sentinel-1 radar passes** (bars: water seen through cloud as a share of the largest area radar
has seen for this tank; red bars are the passes during Cyclone Ditwah) and **Sentinel-2 monthly water area**
(cloud-free months only).

**Details** — area, capacity, depth, catchment, elevation, sluice, command area, cascade, the tank it flows
to (click to go there), how many tanks feed it, 40-year water occurrence, land cover within 1 km, and where
each value came from (**Measured / Derived / Estimated / Provisional**), plus the OpenStreetMap ids.

### Plan & approve page

- **Scenario** picker (top right).
- **Live**: *Today's plan*: whether heavy rain is forecast and, if so, when the flood plan starts; the forecast rain;
  when it was last updated.
- **Cyclone**: *When the plan starts* (the forecast trigger, the start of heavy rain and when gates close, over
  the rain chart) and *Opening gates earlier holds back more water* (what each timing option would hold back).
- **Drought**: fields grown with the plan vs without coordination, other field crops in the plan, tanks that run
  dry, and the harvest with no plan at all.
- **Cascades** list (largest first) with the optimiser's status for each.
- **Cascade detail**:
  - tiles for that cascade (tanks reaching danger, shortest warning, water leaving the cascade; or fields grown
    and tanks running dry);
  - **Explain this plan**: Gemini 4 Hydrogen explains it in your language from the cascade's own numbers;
  - **Cascade profile**: the longest chain of tanks in the cascade with a time slider;
  - **What each tank should do**: action and result for every tank;
  - **Approve**: type your name (and role) and press **Approve**. The approval is stored with the time and the
    data version (Firestore on Cloud Run). Ellanga never operates a gate.

### Field app

Built for a phone on the bund.

1. **Which tank?** Type a tank or village name and pick it.
2. **What do you see?** Type, press **Speak instead** to dictate, or tap an example (1, 2, 3).
3. **Add a photo** (optional; it is compressed on the phone).
4. **Send report.** With no signal the report is saved on the phone and sent automatically when the signal
   returns (you'll see a banner).

The result shows an urgency (low, check soon, urgent, emergency), advice, the probabilities it is based on and
which model judged it (the Gemini Decisions API when available, otherwise Gemini 4 Hydrogen, otherwise fixed
offline rules). **In danger now? Leave the area first, then call the Grama Niladhari.** Recent reports from
the field are listed below.

### How it works page

- **Why a cyclone and a drought?** and **Checked against satellite radar**.
- **How a plan is made**: data → water model → optimiser → Gemini → people decide.
- **Google AI in use right now**: each model, its job and whether it is working (live from the server).
- **Open to other agents**: the A2A agent card and the MCP server address.
- **Where the data comes from**: every source and its status.
- **How the comparisons are made** and **Known limits**.
- **Live tank sensor**: live readings from the ESP32 node or the simulator, with a chart of measured and filtered
  levels.
- **Safety checks you can try**: the Sri Lankan Tamil check (paste Tamil text and see Indian Tamil words
  rewritten) and the prompt-injection firewall (try an attack).
- **Automatic checks**: every evaluation and its result.

### Ask Ellanga (assistant)

A Google ADK agent on Gemini 4 Hydrogen with seven tools over the model and the live forecast: find a tank,
a tank's status, a cascade's facts, tanks at risk, basin summary, gate timing and the rain forecast. It answers
in the interface language and says when a number is estimated. Under each answer, "Checked:" lists the tools it
used. **↻** starts a new conversation.

Good questions: *Which tanks are most at risk in the cyclone?* · *Is heavy rain forecast for the next three days?*
· *What does the drought plan say for Bulankulama?* · *Why does Nuwara Wewa open its gates early?*

### Guided tour (presenter mode)

18 steps covering every screen. Each step sets the scene (page, scenario, time, tank, 3D camera) and rings the
part of the screen being described.

| Key | Action |
| --- | --- |
| → , Page Down, Space | next step |
| ← , Page Up | previous step |
| Esc | close |
| Auto-play | moves on by itself (12–20 seconds per step) |

A presentation clicker that sends Page Down / Page Up works. The steps: welcome · real tanks and drainage ·
starting from satellite radar · the cascade in 3D · Cyclone Ditwah · the forecast warning · without
coordination · with the plan · one tank up close · a spoken warning · plan and approve · the Yala drought ·
today's forecast · field reports · the sensor · Ask Ellanga · automatic checks · close.

---

## Part 3 — How to…

**Replay the cyclone.** Map → scenario *Cyclone Ditwah* → ▶. To compare, pause at the peak and switch
*With Ellanga plan* / *Without coordination*.

**Find a tank.** Type in the search box on the left (any language or the village name), or ask the assistant
"find Thirappane".

**Send a warning in Tamil.** Open the tank → Now → Send a warning → தமிழ் → Send a warning → Listen.

**Explain and approve a cascade's plan.** Plan & approve → pick the cascade → Explain this plan → read →
type your name and role → Approve.

**See today.** Map → scenario *Live · today and the next 10 days*. Drag the time bar to look ahead. The flood plan
tile says *Off* when no day with 80 mm or more is forecast.

**Report a problem with no signal.** Field app → pick the tank → describe → Send report. It waits on the phone
and goes when signal returns.

**See the cascade in 3D.** Map → 3D → click a tank → Orbit. **Whole basin** to go back.

**Show the live sensor.** Run the node (or `make sensor-sim`) → How it works → Live tank sensor. The map shows a
Live sensor badge on that tank.

**Present the demo.** Open the app on the projector at 1440×900 → Guided tour → talk over each step → →.
See `docs/DEMO_SCRIPT.md` for a timed script and likely questions.

---

## Part 4 — Reading the numbers

**Cyclone Ditwah (replay of 24 Nov – 4 Dec 2025)**

| Number | Meaning |
| --- | --- |
| Tanks at critical level / on warning | Tanks within 25 cm / 50 cm of their bund top at the current hour |
| Warning before danger | Median hours from the forecast trigger until a tank first reaches critical level (60 h for the 46 tanks that do; shortest 49 h). A tank already in danger before the trigger would be counted separately (none in this replay) |
| Flood water held back | How much less water leaves the basin with the plan (13.1 million m³, about 4% of the storm's outflow). Gates cannot hold back a cyclone; warnings are the main benefit |
| 23 gated tanks opened early | Gated tanks the plan opens at the forecast trigger |
| 347 mm | The heaviest 24 hours of basin-average rain |
| 23 h before heavy rain | When the archived 2-day forecast triggered the plan (hour 35 of the replay) |
| 159 of 194 | Radar-sized tanks that the Sentinel-1 pass of 2 December 2025 shows full; the model has all 194 full (mean difference 9 points of fill) |

**Yala drought (1 Aug – 30 Sep 2026)**

| Number | Meaning |
| --- | --- |
| Fields that can be grown | Full-yield-equivalent hectares harvested with the plan (6,471 ha) vs conventional paddy planning (3,406 ha) |
| Other field crops in the plan | Hectares switched from paddy to crops needing about a third of the water (3,139 ha) |
| Tanks that run dry | Tanks reaching dead storage (53 with the plan, 52 without) |
| Harvest with no plan | Planting what each tank appears to hold, ignoring losses: 128 ha harvested of 6,667 ha planted |

Harvest follows the FAO-33 yield response to the water actually delivered by the simulation, and a crop fails
if its tank runs dry before the last days.

**What is estimated:** depth, capacity, sluice size, spillway width and command area come from each tank's size.
Before the heavy rain the model is wetter than radar shows (on 26 Nov 2025 the model has most tanks full; radar
shows a median of 85% of full extent). These limits are shown in the app.

---

## Part 5 — Technical reference

### Architecture

```
OpenStreetMap ─┐                                  ┌─ Gemini on Vertex AI: briefs (Neon), alerts, explanations,
GeoNames ──────┤                                  │  triage, assistant (Hydrogen), voice (Flash TTS)
Open-Meteo ────┼─ pipeline/basin ─ registry.json ─┼─ ADK agent ── A2A /a2a · MCP /mcp
Earth Engine ──┘   (249 tanks)     satellite.json │
                                                  ├─ hydrology engine + CP-SAT optimiser → plans (cached)
Google Weather API (live) ─────────────────────── ┤
ESP32 sensor (HMAC) ──── /api/edge/telemetry ──── └─ FastAPI ─▶ React PWA (2D/3D map, plan, field, lab, tour)
                                                     Cloud Run · Firestore · Secret Manager
```

One container on Cloud Run serves the web app, the REST API, the A2A agent and the MCP server.

### Data pipeline (`make data`)

1. `step01_osm_tanks.py`: water polygons tagged as reservoirs/tanks from OpenStreetMap (Overpass).
2. `step02_names.py`: names; unnamed tanks take the nearest GeoNames village ("Tank near …").
3. `step03_weather.py`: hourly ERA5 on a 3×3 grid (Ditwah from 10 Nov 2025, Yala 2026, recent), archived forecasts.
4. `step04_local_names.py`: Sinhala and Tamil names (Gemini transliteration, flagged for review).
5. `step05_earth_engine.py`: for every tank, MERIT Hydro D8 flow tracing (outlet, path, the tanks it passes),
   GLO-30 elevation, JRC occurrence, Open Buildings in a 250 m × 3 km corridor, Dynamic World land cover,
   Sentinel-2 monthly water (MNDWI, Cloud Score+) and every Sentinel-1 pass since October 2024 (VV < −15.5 dB).
   Flow is traced on a grid 6 km wider than the study area, so edge tanks keep their paths. A full run takes
   about 10 minutes and under 10 EECU-hours, far within the Contributor tier's 1,000 a month
   (`--only topology` or `--only history` re-runs one part).
6. `step06_build_registry.py`: receivers must be at least a quarter of the source tank's area (a reservoir's
   spill runs down the river, not through a village tank) and never a small tank whose outlet is a river beside
   it; a tank's local catchment excludes the drainage of every tank whose water passes through it first; cascades are the connected chains; hydraulic
   parameters are estimated from size; every field carries its provenance.

### Water model (`packages/hydrology`)

Hourly balance for every tank: rain on the water surface, catchment runoff (SCS curve number with antecedent
moisture), spill from upstream tanks, sluice release and return flow, evaporation and seepage. Spill uses the
exact solution of weir recession, so small tanks with wide spillways stay stable at any time step. The books
balance to within about 10⁻⁶ m³.

**Starting levels from radar:** for each replay, the last Sentinel-1 pass before it gives each tank's water
area, divided by the largest area radar has seen for that tank outside the replay's own dates (this cancels
radar's steady biases: floating plants look dry, wet fields look like water). Tanks under 4 ha take the median.
The model then runs forward on the real rain from the pass to the start of the replay (234 hours and 153 mm for
Ditwah).

### Optimiser (`packages/optimizer`)

OR-Tools CP-SAT per cascade, deterministic (fixed seed, one worker, deterministic time limit), so the same
inputs always give the same plan.

- **Flood:** chooses each gated tank's sluice notch within sluice capacity, safe drawdown and dead storage. A
  release may never leave a downstream tank worse off than doing nothing (a volume-based coupling rule). The
  plan opens at the forecast trigger and closes after the storm.
- **Drought:** chooses each tank's Bethma share and other-field-crop hectares within its water budget (storage
  above dead storage, minus the season's evaporation and seepage, plus return flow from upstream). Every tank
  gets at least a quarter of its command area when its water allows (soft rule), then the water grows as many
  hectares as possible. Blocks under half a hectare are not planted. The plan is then simulated with daily
  sluice turns that follow the falling level.

### Flood trigger and warning time

The trigger is the first hour where the archived 2-day-ahead forecast shows 80 mm or more in 24 hours (the live
card uses the same rule on the Google Weather forecast). Warning time = hours from the trigger to a tank's
first critical hour.

### AI layer (`apps/api/ellanga_api/ai`)

| Model (Vertex AI) | Job |
| --- | --- |
| gemini-4-neon | Situation briefs |
| gemini-4-hydrogen | Village alerts, plan explanations, field triage (photo + text), the ADK assistant |
| gemini-3.8-flash-tts | Spoken alerts |
| gemini-decision-1 (Decisions API) | Calibrated bund-safety triage, when the API key has credit |

Every prompt gets only facts computed by the model; outputs are JSON-schema structured; every number in a brief is
checked against the facts before it is served (one retry, then the app's own summary); responses are cached by
prompt; there is a daily cap (`ELLANGA_AI_DAILY_CALLS`, default 1,500) and a per-visitor limit (20 a minute).
A prompt-injection firewall (English, Sinhala, Tamil) screens free text; Model Armor can be switched on.
Tamil output passes a Sri Lankan Tamil lexical linter (ஏரி → குளம், கலிங்கல் → வான், …).

### Agents

- **A2A:** agent card at `/.well-known/agent-card.json`, JSON-RPC at `/a2a/`.
- **MCP:** streamable HTTP at `/mcp/` (stateless, JSON responses) with the same seven tools.

```bash
curl -s https://ellanga-vqnlbkvnjq-el.a.run.app/.well-known/agent-card.json | head
```

### REST API

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health`, `GET /api/config` | Status, integrations, models; public config |
| `GET /api/registry`, `/api/geometry`, `/api/flows` | Tanks, outlines, drainage paths |
| `GET /api/scenarios`, `/api/scenarios/{key}` | Scenario list and full results (`live` for Live mode) |
| `GET /api/scenarios/{key}/cascades/{id}` | One cascade's facts |
| `GET /api/tanks/{id}?scenario=` | One tank, its satellite history and its plan |
| `GET /api/forecast` | Live Weather API forecast and flood trigger |
| `GET /api/brief`, `GET /api/explain`, `POST /api/alerts`, `GET /api/audio/{file}` | Gemini brief, explanation, alert, audio |
| `POST /api/triage`, `GET /api/reports` | Field reports |
| `POST /api/copilot` | Assistant |
| `POST/GET /api/approvals` | Plan approvals |
| `POST /api/lint` | Sri Lankan Tamil check |
| `POST /api/edge/telemetry`, `GET /api/edge/readings` | Signed sensor readings |
| `GET /api/evals`, `GET /api/ai/status` | Evaluation report, AI usage |

### Sensor protocol

Canonical string `tank_id|device_id|seq_no|ts_epoch_ms|level:.4f|rain:.2f|moisture:.2f`, signed with
HMAC-SHA256 (`EDGE_HMAC_SECRET`). The server rejects a wrong signature or a sequence number that is not higher
than the device's last one (401), runs a two-state Kalman filter (level and rate; jumps over 25 cm are ignored
as glitches; a rise over 15 cm/h is a surge), stores readings in Firestore and reloads them at start-up. See
`firmware/esp32_tank_node/README.md` for the hardware and `scripts/edge_simulator.py` for the simulator.

### Running and deploying

```bash
make bootstrap          # install
make dev                # API :8000, web :5173
make check              # secret scan, lint, types, tests
make evals              # deterministic checks → evals/report.json  (make evals-live adds Gemini checks)
make data               # rebuild the dataset (Earth Engine step included)
make sensor-sim         # signed sensor readings to the local server
make deploy             # Cloud Build + Cloud Run (infra/gcp/deploy.sh)
```

Configuration (environment): `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`,
`GEMINI_API_KEY` (Decisions API), `GOOGLE_MAPS_BROWSER_KEY`, `GOOGLE_WEATHER_API_KEY`, `EDGE_HMAC_SECRET`,
`ELLANGA_STORE=firestore`, `ELLANGA_PUBLIC_URL`, `ELLANGA_AI_DAILY_CALLS`, `ELLANGA_PREWARM_AI`. On Cloud Run the
keys come from Secret Manager and Gemini runs through the service account (no key in the container).

**Do I need to refresh the data?** No. Live mode keeps itself current on Cloud Run: when someone opens it and it is
more than three hours old, the server fetches today's weather and rebuilds it in a few seconds, and a background check
with Earth Engine looks for new Sentinel-1 passes every 12 hours. (Cloud Run only gives a container CPU while it
serves a request, which is why the rebuild happens when Live mode is opened rather than on a timer. An optional Cloud
Scheduler job can call `POST /api/live/refresh` every three hours so it is also fresh before anyone opens it.) The two replays are fixed past events
and never change.

**If you want to rebuild everything anyway** (for example, after new tanks are mapped in OpenStreetMap), run these on
your Mac, in the project folder, from a terminal. The heavy work runs in Google Cloud (Earth Engine, Vertex AI and
Cloud Build); your laptop only sends the requests.

1. Once: `gcloud auth login`, `gcloud auth application-default login`, `gcloud config set project axiomata-triathlon-26`,
   then `make bootstrap`.
2. `make data` (about 10 minutes: OpenStreetMap, names, weather and the Earth Engine step).
3. `make evals-live` (a few minutes; a handful of Gemini calls). If a headline number changed, update it in `README.md`
   and `docs/DEMO_SCRIPT.md`.
4. `make deploy` (about 8 minutes: Cloud Build builds the container in Google Cloud and Cloud Run serves it).

**Cost:** one always-warm Cloud Run instance is about US$1 a day; Gemini is cached and capped. After the
finals: `gcloud run services update ellanga --min-instances=0 --region=asia-south1`.

### Tests and evaluations

`make test` runs the Python tests (physics, planning, API, sensor, forecast, evals). `make evals` writes
`evals/report.json`, shown on How it works: physics checks, data checks, the radar check, planning checks,
determinism, the Tamil linter, the firewall and (with `--live`) Gemini grounding.

---

## Part 6 — Troubleshooting

| Problem | What to do |
| --- | --- |
| Live mode is missing from the list | It appears about a minute after the server starts (it fetches today's weather first). |
| The map is grey or says it needs a key | The Maps browser key must allow the site's address (Cloud Console → APIs & Services → Credentials). The app says so when Google refuses the key. |
| The map turns white | After an update, reload twice (or press Cmd+Shift+R once) so the browser drops the old offline copy. If the graphics driver drops the map, the app rebuilds it in a lighter mode by itself. |
| 3D view says it cannot be shown | The browser needs WebGL 2; update it or use Chrome. The 2D map keeps working. |
| An AI box says Gemini is unavailable | The daily cap may be reached or Vertex AI unreachable; the app shows fixed text instead and keeps working. |
| Field triage says "offline safety rules" | No signal or no AI: the fixed rules still give an urgency; the report is kept and sent later. |
| The sensor panel says no sensor reported | Power the node (check Wi-Fi and secret) or run the simulator; readings older than 10 minutes don't show as live. |
| The tour's arrow keys stop working | Click on the tour card once (a text box had focus), or use Page Down / Page Up. |
| Sinhala or Tamil text looks cut off | Narrow windows hide the logo text and button labels first; widen the window or use the ☰ menu. |

---

## Glossary (English · සිංහල · தமிழ்)

| English | සිංහල | தமிழ் |
| --- | --- | --- |
| Tank | වැව | குளம் |
| Cascade | වැව් පද්ධතිය / එල්ලංග | குளத் தொகுதி |
| Bund | වැව් බැම්ම | குளக்கட்டு |
| Spillway | වාන | வான் |
| Sluice | සොරොව්ව | மதகு |
| Wet season / dry season | මහ / යල | பெரும்போகம் / சிறுபோகம் |
| Village officer | ග්‍රාම නිලධාරී | கிராம உத்தியோகத்தர் |

*Sinhala and Tamil interface text is a Gemini translation awaiting review by native speakers.*
