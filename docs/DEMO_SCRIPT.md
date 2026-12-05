# Ellanga demo scripts

Two versions: the **finals presentation** (about 6 minutes, driven by the in-app guided tour) and the
**3-minute submission video**. Numbers come from `evals/report.json`; if the data is refreshed, re-read them from
the app.

## Before you present

- Open https://ellanga-vqnlbkvnjq-el.a.run.app in Chrome at 1440×900 (or the projector's resolution), light mode,
  English. Hide the bookmarks bar; zoom 100 %.
- Warm up the AI answers once (they are cached afterwards): run the tour from start to end the day before and again
  an hour before you present. Open each tank you plan to show and press **Send a warning** once in Sinhala.
- Sensor: power the bench node on the venue Wi-Fi or a phone hotspot and check **How it works → Live tank sensor**
  says **Live**. No node? Start the simulator against the live service a minute before the sensor step:
  `EDGE_HMAC_SECRET=... uv run python scripts/edge_simulator.py --url https://ellanga-vqnlbkvnjq-el.a.run.app --count 120`
- Have a clicker that sends Page Down / Page Up, or use the arrow keys.
- Backup: keep the recorded video and the screenshots in `docs/img` on the laptop in case the venue network fails.

## Finals presentation (≈ 6 minutes, with the guided tour)

Press **Guided tour**. Each step sets the scene; you talk over it, then press →.

| # | Step on screen | Say (about 15–20 seconds each) |
|---|---|---|
| 1 | Welcome | "Sri Lanka's dry zone runs on thousands of village tanks linked in cascades. Ellanga is a digital twin of 249 of them around Anuradhapura: it warns before floods and shares water in droughts." |
| 2 | Real tanks, real drainage | "Every outline is a real tank from OpenStreetMap. These blue lines are drainage paths we traced with Google Earth Engine from terrain data: water spilling from one tank runs down them to the next." |
| 3 | Starting from satellites | "Most tanks have no gauge, so we start from what satellites saw. Sentinel-1 radar sees through cloud. Each replay starts from the last radar pass before it and runs forward on the real rain." |
| 4 | The cascade in 3D | "This is Google's photorealistic 3D map. Each column's height is how full the tank is, its colour the risk." (let it orbit for a few seconds) |
| 5 | Cyclone Ditwah | "Cyclone Ditwah, November 2025. We replay the real hourly rain: 347 millimetres in the heaviest 24 hours." |
| 6 | The forecast warning | "The forecast archived at the time showed the heavy rain 23 hours before it began. That's when our plan starts. No hindsight." |
| 7 | Without coordination | "Without coordination, every tank fills and spills on its own. 25 tanks come close to the top of their bund." |
| 8 | With the plan | "With the plan, 23 gated tanks open early. Small tanks can't be drained in a cyclone, so their villages get warned: a median of 60 hours before danger. We're honest about the physics: gates hold back 13 million cubic metres, about 2 % of the storm. Warnings are what save people." |
| 9 | One tank up close | "Every tank: its level with and without the plan, the buildings downstream from Google Open Buildings, and the tanks its water reaches next." |
| 10 | A spoken warning | "Gemini writes the warning in Sinhala, Tamil or English, a Sri Lankan Tamil checker fixes the vocabulary, and Gemini reads it aloud." (let 3–4 s of audio play) |
| 11 | Plan and approve | "OR-Tools CP-SAT plans each cascade within every tank's physical limits. Gemini explains it from the model's numbers, and an engineer approves it by name. Ellanga never operates a gate." |
| 12 | The Yala drought | "In a drought the same tool shares water: a Bethma plan with other field crops harvests 6,356 hectares instead of 3,341 of paddy, and releases less water." |
| 13 | Today's forecast | "And it runs on today: this is the live Google Weather forecast through the same trigger." |
| 14 | Field reports | "Farmers report seepage from the bund with text, voice and a photo, even with no signal. Gemini judges how urgent it is." |
| 15 | The sensor | Hardware segment, below. |
| 16 | Ask Ellanga | "The assistant is a Google ADK agent with tools over the model and the live forecast, also published over A2A and MCP for other agents." |
| 17 | Automatic checks | "Every number is checked: 24 automatic checks, including the model against satellite radar after the storm, and Gemini quoting only the model's numbers." |
| 18 | Close | "Ellanga: early warnings and fair water for Sri Lanka's tank cascades, built on Earth Engine, Gemini, Maps and Cloud Run, with people making every decision. Thank you." |

### Hardware segment (step 15, about 40 seconds)

With the bench node on the table (see `firmware/esp32_tank_node/README.md`):

1. "This is our prototype water-level node: an ESP32 with a waterproof ultrasonic sensor."
2. Pour water into the bucket: the level and the trend rise on screen within seconds; the map shows a *Live sensor*
   badge on the tank.
3. "Every reading is signed. A forged or replayed packet is rejected, and a splash on the sensor is filtered out."
4. "It's a bench prototype today; next we mount it in a stilling pipe on a real tank and add LoRa or GSM for tanks
   without Wi-Fi."

Without the node, say: "This is the simulator, signing readings exactly like the device", and point at the chart
(the `storm` profile shows a splash being ignored).

## 3-minute submission video

Record the same tour at 1440×900, talking faster, and skip steps 2, 9 and 13:
welcome (0:00) → radar (0:15) → 3D (0:30) → storm and forecast (0:45) → without / with (1:05) → spoken warning
(1:30) → plan and approve (1:50) → drought (2:05) → field app and sensor (2:20) → assistant and checks (2:40) →
close (2:55). Label the sensor clip "bench prototype" or "simulator".

## Questions judges are likely to ask

**Is this real data or a simulation?** Both, and the app labels which is which. Tanks, drainage, elevation,
buildings, rain and radar are measured. Tank depth, capacity and sluice size are estimated from size. Levels are
simulated because village tanks have no gauges; radar starts each replay and checks it afterwards (159 of 194
tanks agree after the storm).

**Why Cyclone Ditwah and a drought?** Tanks exist for both: catching the monsoon and carrying water through the dry
season. Ditwah is the most recent disaster, so we ask whether coordination would have helped, using only the
forecast that existed then. The drought is the other half. The live forecast card runs the same trigger on today.

**How accurate is it?** The water balance closes to about a millionth of a cubic metre; the plan uses the archived
forecast, not hindsight; after the storm the model agrees with radar for 82 % of radar-sized tanks. Before the storm
the model is wetter than radar shows: that is in the known limits.

**Doesn't opening gates make things worse downstream?** The optimiser forbids any release that leaves a downstream
tank worse off than doing nothing; the eval checks that no tank loses more than 1 cm of margin.

**Can gates stop a cyclone?** No. Small tank sluices are 150–300 mm pipes. That's why the main output for small
tanks is a warning, 60 hours ahead in the median.

**What does Gemini decide?** Nothing on its own. It explains plans, writes warnings, triages reports and answers
questions, always from the model's numbers, checked automatically. An engineer approves every plan.

**Will it scale?** The pipeline is automatic: any area with OpenStreetMap tanks and Earth Engine coverage. 249 tanks
plan in about 40 seconds on one machine, and cascades are planned independently, so the next step is running it
district by district.

**What does it cost?** About US$1 a day on Cloud Run with one warm instance; Gemini calls are cached and capped.
Earth Engine runs on the noncommercial Contributor tier: a full data refresh uses about 3.6 of its 1,000 monthly
EECU-hours.

**What happens with no signal?** The field app saves reports on the phone and sends them later; triage falls back to
fixed safety rules. Warnings can be sent by the officer who has signal.

**Who would use it?** Irrigation engineers and Agrarian Development officers for planning and approval, farmer
organisations for Bethma shares, and village officers for warnings.
