.PHONY: bootstrap dev api web test lint format typecheck verify-no-mocks evals evals-live translate data check docker deploy sensor-sim

# Hermetic test environment: no AI keys, no network side effects, no bytecode or caches in the repo.
TEST_ENV = GEMINI_API_KEY= GOOGLE_GENAI_USE_VERTEXAI=false ELLANGA_PREWARM_AI=false PYTHONDONTWRITEBYTECODE=1

bootstrap:
	uv sync --all-packages --dev
	cd apps/web && pnpm install

api:
	uv run uvicorn ellanga_api.main:app --reload --host 127.0.0.1 --port 8000

web:
	cd apps/web && pnpm dev

dev:
	@echo "API on :8000, web app on :5173 (use :5173 while developing)"
	(uv run uvicorn ellanga_api.main:app --reload --host 127.0.0.1 --port 8000) & \
	(cd apps/web && pnpm dev) & \
	wait

test:
	$(TEST_ENV) uv run pytest -q -p no:cacheprovider

lint:
	uv run ruff check packages apps/api evals pipeline scripts
	uv run ruff format --check packages apps/api evals pipeline scripts

format:
	uv run ruff format packages apps/api evals pipeline scripts

typecheck:
	cd apps/web && pnpm typecheck

verify-no-mocks:
	uv run python scripts/verify_no_mocks.py

# Physics, planning, data and safety checks -> evals/report.json (shown on the "How it works" page)
evals:
	$(TEST_ENV) uv run python evals/run_evals.py

# Same, plus Gemini groundedness checks on Vertex AI (a handful of calls)
evals-live:
	uv run python evals/run_evals.py --live

# Sinhala and Tamil UI strings from en.ts (Gemini on Vertex AI + Sri Lankan Tamil linter)
translate:
	uv run python scripts/translate_ui.py

# Rebuild the basin dataset (OpenStreetMap, GeoNames, Open-Meteo, optional Earth Engine)
data:
	uv run python pipeline/basin/step01_osm_tanks.py
	uv run python pipeline/basin/step02_names.py
	uv run python pipeline/basin/step03_weather.py
	uv run python pipeline/basin/step04_local_names.py
	uv run python pipeline/basin/step05_earth_engine.py || echo "WARNING: the Earth Engine step failed; step 6 reuses the existing ee_features.json and satellite.json"
	uv run python pipeline/basin/step06_build_registry.py

# Signed water-level readings exactly like the ESP32 node, for the live sensor panel (local server by default)
sensor-sim:
	uv run python scripts/edge_simulator.py $(ARGS)

check: verify-no-mocks lint typecheck test
	@echo "All checks passed."

docker:
	docker compose up --build

deploy:
	bash infra/gcp/deploy.sh
