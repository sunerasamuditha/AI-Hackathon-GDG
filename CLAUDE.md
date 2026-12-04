# CLAUDE.md — Ellanga Engineering Invariants & Agent Boundaries

`Ellanga` is a **100% real, software-first neuro-symbolic multi-agent digital twin** for Sri Lanka's ancient Thirappane 6-tank cascade (*Track 2: Sustainability*, DevFest Sri Lanka 2026 AI Hackathon).

## Non-Negotiable Invariants
1. **Zero Fakes / Zero Unbuilt Research Claims:**
   - NEVER use `Math.random()` or Python `random.*` in production packages (`packages/`, `apps/api/ellanga_api/`, `apps/web/src/`). Enforced by `scripts/verify_no_mocks.py` in CI.
   - NEVER claim or implement conceptual `A2A-Lite` CoAP/CBOR or fake TinyML dam-failure classifiers. Hardware bridge uses clean, proven HTTPS/JSON + HMAC-SHA256 (`POST /api/edge/telemetry`).
   - NEVER commit `.env` files or API keys (`AIza...`). Enforced by `gitleaks` + `verify_no_mocks.py`.
2. **Hydrological & Physics Honesty:**
   - Small minor tanks (*kuda wew*, DAD <=80 ha) have ungated spillways and 150–300 mm *sorowwa* pipes (`0.069–0.275 m³/s`). NEVER let an LLM claim small sluices stop Cyclone Ditwah (300 mm/24h). OR-Tools CP-SAT enforces physical `sluice_q_max_m3s` and emits counterfactual proofs.
   - Sentinel-1C/1D SAR is 6-day cloud-penetrating state assimilation (NOT real-time flood detection), with explicit aquatic-weed & siltation uncertainty bands.
3. **Current Late-2026 Google AI SDKs ONLY:**
   - Python: `google-genai >= 3.5.0`, `google-adk >= 2.14.0`, `mcp >= 1.6.0`. NEVER use deprecated `google-generativeai` or `gemini-2.5-*` / `gemini-2.0-*` / `gemini-1.5-*` or `gemini-3.5-transcribe` (no `si`/`ta`).
   - Models: `gemini-4-hydrogen` (primary), `gemini-4-neon` (arbitrator, env-fallback to `gemini-4-hydrogen`), `gemini-decision-1` (`v1beta`, 0 output tokens), `gemini-3.8-live` (ephemeral token voice+camera), `gemini-3.8-flash-tts` (Sinhala/SL-Tamil Voice Design), `gemini-embedding-2` (semantic fidelity gate).
4. **Sri Lankan Tamil Linguistic Safety:**
   - Every Tamil alert MUST pass the deterministic Sri Lankan Tamil lexical linter blocking Indian-Tamil leaks (`ஏரி`, `கலிங்கல்`, `குறுவை`, `சம்பா`, `VAO`) and enforcing Sri Lankan irrigation vocabulary (`குளம்`, `குளக்கட்டு`, `வான்`, `மதகு`, `பெரும்போகம்`/`சிறுபோகம்`, `கிராம உத்தியோகத்தர்`).
5. **Single Source of Truth Contracts:**
   - All shared schemas live in `packages/contracts/ellanga_contracts/models.py`. Do NOT duplicate incompatible dicts across packages.

## Disjoint Directory Ownership (Parallel Subagent Rules)
- `packages/contracts/` — Frozen shared Pydantic v2 schemas (Coordinator only).
- `packages/hydrology/` — Agent A (IWMI RR-48 Thirappane ODE, scenarios, SAR assimilation math).
- `packages/optimizer/` — Agent B (OR-Tools CP-SAT dual-regime solver, counterfactuals, crew routing).
- `pipeline/geo/` — Agent C (Open-Meteo Ditwah ERA5 fetch, GEE Sentinel-1/AlphaEarth script + cached JSON/GeoJSON, Thirappane DEM heightmap generator).
- `apps/api/ellanga_api/` — Agents D/E/F (FastAPI single-origin, wired FastMCP, ADK 2.14 A2A mesh, Model Armor, Voice/Decisions/TTS, Edge telemetry).
- `firmware/esp32_tank_node/` — Agent F (Clean ESP32-S3 HTTPS+HMAC sketch).
- `apps/web/` — Agents G1/G2 (React 19 + TS + Vite PWA, Dexie offline, 2D Hydro-Graph + 3D WebGPU/WebGL2 DEM).
- `evals/` & `infra/gcp/` — Agent H (Automated eval harness, Cloud Run + WIF deploy, Docker).
