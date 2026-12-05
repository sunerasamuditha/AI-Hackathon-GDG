# Submission checklist (DevFest Sri Lanka 2026 AI Hackathon)

Deadline: **10 December 2026**. Team lock: **5 December**. Finalists: 21 December. Finals: 3 January 2027.

## Must do (team)

- [ ] **Team lock by 5 December.**
- [ ] **Register the Cloud project for Earth Engine** (one click, noncommercial):
      https://console.cloud.google.com/earth-engine/configuration?project=axiomata-triathlon-26
      then run `make data` and redeploy. This turns on measured flow paths, satellite water history and building
      counts, and removes the "provisional topology" limit.
- [ ] **Claim the Gemini credits (1–7 December, +5 bonus)** and top up the AI Studio project behind
      `GEMINI_API_KEY`, so field triage uses the calibrated Decisions API instead of the Hydrogen fallback.
- [ ] **Antigravity screenshot (+5 bonus):** take it while you use Antigravity on this repository.
- [ ] Fill in "AI tools used to build" at the end of `README.md`.
- [ ] Ask a Sinhala and a Tamil speaker to read `apps/web/src/lib/i18n/si.ts` and `ta.ts` (Gemini translations).
- [ ] Record the 3-minute video with `docs/DEMO_SCRIPT.md`.

## Already done

- [x] Live on Cloud Run (one warm instance, Vertex AI through the runtime service account, keys in Secret Manager).
- [x] Maps browser key restricted to the Cloud Run URLs and localhost (live: https://ellanga-vqnlbkvnjq-el.a.run.app).
- [x] `make check`: secret/mock scan, lint, types, 63 tests. `make evals`: 22/22 checks.
- [x] Trilingual UI, light/dark, phone layouts, offline field reports.

## Rubric map

| Criterion (points) | Where to look |
|---|---|
| Impact (25) | Map + Plan pages: 60 h median warning, 12.9 million m³ held back, 5,200 vs 1,173 ha |
| Google AI & tech depth (25) | Gemini 4 Hydrogen/Neon on Vertex AI, TTS, Decisions API, ADK agent, A2A, MCP, Maps JS, Weather API, Cloud Run, Firestore, Secret Manager, Earth Engine pipeline |
| Innovation (20) | Forecast-triggered cascade planning with CP-SAT; "never leave a downstream tank worse off" coupling; grounded Gemini briefs |
| Working prototype (15) | Live URL, `make check`, `make evals` |
| Presentation (10) | Guided tour, `docs/DEMO_SCRIPT.md` |
| Responsible AI (5) | Human approval, grounded-number eval, Tamil linter, multilingual prompt firewall, AI-off fallbacks |

## Budget watch (about US$100)

Cloud Run with one warm instance costs about US$1 a day. Gemini calls are cached and capped at 1,500 a day
(`ELLANGA_AI_DAILY_CALLS`). Check the billing report weekly; scale to zero after the finals with
`gcloud run services update ellanga --min-instances=0 --region=asia-south1`.
