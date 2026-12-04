.PHONY: bootstrap dev api web test lint typecheck verify-no-mocks verify-all evals docker

bootstrap:
	uv sync --all-packages --dev
	cd apps/web && pnpm install

api:
	uv run uvicorn ellanga_api.main:app --reload --host 0.0.0.0 --port 8000

web:
	cd apps/web && pnpm dev

dev:
	@echo "Starting FastAPI (:8000) and Vite PWA (:5173)..."
	(uv run uvicorn ellanga_api.main:app --reload --host 0.0.0.0 --port 8000) & \
	(cd apps/web && pnpm dev) & \
	wait

test:
	uv run pytest -q

lint:
	uv run ruff check packages apps/api evals pipeline scripts

typecheck:
	cd apps/web && pnpm typecheck

verify-no-mocks:
	uv run python scripts/verify_no_mocks.py

evals:
	uv run python evals/run_evals.py

verify-all: verify-no-mocks lint test typecheck
	@echo "ALL VERIFICATION GATES PASSED."

docker:
	docker compose up --build
