# Submission checklist (DevFest Sri Lanka 2026 AI Hackathon)

Deadline: **10 December 2026**. Team lock: **5 December**. Finalists: 21 December. Finals: 3 January 2027.

## Must do (team)

- [ ] **Team lock by 5 December.**
- [ ] **Claim the Gemini credits (1–7 December, +5 bonus)** and top up the AI Studio project behind
      `GEMINI_API_KEY`, so field triage uses the calibrated Decisions API instead of the Hydrogen fallback.
- [ ] **Antigravity screenshot (+5 bonus):** take it while you use Antigravity on this repository.
- [ ] Fill in "AI tools used to build" at the end of `README.md`.
- [ ] Ask a Sinhala and a Tamil speaker to read `apps/web/src/lib/i18n/si.ts` and `ta.ts` (Gemini translations).
- [ ] Record the 3-minute video with `docs/DEMO_SCRIPT.md` (label the sensor clip as bench prototype or simulator).
- [ ] Optional for the finals: build the bench sensor node (`firmware/esp32_tank_node/README.md`, about US$35).

## Already done

- [x] Earth Engine registered (noncommercial, Contributor tier) and the full Earth Engine step run: measured drainage
      paths, elevation, buildings downstream, land cover, Sentinel-1/2 water history since Oct 2024 (under 10 EECU-hours).
- [x] Replays start from Sentinel-1 radar; the Ditwah replay is checked against radar after the storm.
- [x] Live on Cloud Run (one warm instance, Vertex AI through the runtime service account, keys in Secret Manager).
- [x] Maps browser key restricted to the Cloud Run URLs and localhost (live: https://ellanga-vqnlbkvnjq-el.a.run.app);
      the 3D map works with the same key.
- [x] `make check`: secret/mock scan, lint, types, 110 tests. `make evals-live`: 25/25 checks.
- [x] Live mode: today's levels from the latest radar pass and the rain since, ten days of Google Weather forecast,
      never more than three hours old (rebuilt when opened); new radar passes fetched from Earth Engine every 12 hours.
- [x] Trilingual UI, light/dark, phone layouts, offline field reports, 2D and 3D maps, guided tour, user guide.
- [x] Cloud Scheduler refreshes Live mode every 3 hours (`infra/gcp/scheduler.sh`; Google-signed OIDC only).
- [x] December code review acted on: catchment and edge-path data errors, the spill step, causal radar starting
      levels, planner timeouts, grounding-guard gaps, A2A firewall bypass, upload checks, Tamil linter and field
      triage false alarms. Each fix has a regression test (`apps/api/tests/test_audit_fixes.py`).

## Before the finals (3 January)

Nothing needs refreshing: Live mode updates itself on Cloud Run (today's weather whenever it is opened and more than
three hours old, new Sentinel-1 passes from Earth Engine every 12 hours), and the replays are fixed past events. Open
Live mode once a few minutes before you present so the first rebuild has already happened.

1. Run the guided tour twice on the live site (warms the Gemini caches) and test the sensor on the venue network.
2. Optional full rebuild, on your Mac in the project folder (the work runs in Google Cloud): `make data`, then
   `make evals-live`, update any changed numbers in `README.md` and `docs/DEMO_SCRIPT.md`, then `make deploy`.
   See the user guide, Part 5, for the one-time login steps.

## Rubric map

| Criterion (points) | Where to look |
|---|---|
| Impact (25) | Map + Plan pages: 46 tanks warned a median 60 h ahead, 13.1 million m³ held back, 6,471 vs 3,406 ha with less water |
| Google AI & tech depth (25) | Gemini 4 Hydrogen/Neon on Vertex AI, TTS, Decisions API, ADK agent, A2A, MCP, Earth Engine (MERIT Hydro, Sentinel-1/2, Open Buildings, GLO-30, JRC, Dynamic World), Maps JS + Photorealistic 3D Maps, Weather API, Cloud Run, Firestore, Secret Manager |
| Innovation (20) | Forecast-triggered cascade planning with CP-SAT; "never leave a downstream tank worse off"; radar-initialised replays checked against radar; signed sensor path |
| Working prototype (15) | Live URL, `make check`, `make evals`, guided tour |
| Presentation (10) | 18-step presenter tour, 3D fly-through, `docs/DEMO_SCRIPT.md` |
| Responsible AI (5) | Human approval, grounded-number eval, Tamil linter, multilingual prompt firewall, AI-off fallbacks, honest limits |

## Budget watch (about US$100)

Cloud Run with one warm instance costs about US$1 a day. Gemini calls are cached and capped at 1,500 a day
(`ELLANGA_AI_DAILY_CALLS`). The 3D map and Weather API stay within Maps Platform free usage at demo volumes. Check the
billing report weekly; scale to zero after the finals with
`gcloud run services update ellanga --min-instances=0 --region=asia-south1`.
