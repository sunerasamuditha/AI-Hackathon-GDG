# Ellanga — GCP Cloud Run (Gen2) & Docker Deployment Guide

This directory contains production infrastructure scripts for deploying **Ellanga** (single-origin React 19 PWA + FastAPI + ADK 2.15 + FastMCP + OR-Tools CP-SAT) to **Google Cloud Run Gen2** in `asia-south1` (Mumbai — lowest latency GCP region for Sri Lanka) with keyless **Workload Identity Federation (WIF)** and **Secret Manager**.

## 1. Zero-Secret Hygiene

Never hardcode GCP project IDs, service-account JSON keys, or API keys in scripts or Git. All credentials are injected at runtime via Google Cloud Secret Manager:

- `GEMINI_API_KEY` — Google Gemini Developer API key (`gemini-4-hydrogen`, `gemini-4-neon`, `gemini-decision-1`, `gemini-3.8-live`, `gemini-3.8-flash-tts`, `gemini-embedding-2`)
- `EDGE_HMAC_SECRET` — Shared HMAC-SHA256 signing secret for ESP32-S3 / virtual tank telemetry (`POST /api/edge/telemetry`)
- `ALERT_SIGNING_SECRET` — HMAC-SHA256 signing secret for audited Sinhala / Sri Lankan Tamil / English alert briefings

## 2. One-Time Workload Identity Federation (WIF) & IAM Setup

Run [`setup_wif.sh`](./setup_wif.sh) once to provision:

- Artifact Registry Docker repo (`asia-south1`)
- Least-privilege `ellanga-ci-deployer` & `ellanga-runtime` service accounts
- GitHub Actions OIDC Workload Identity Pool & Provider restricted to your `GITHUB_REPO`
- Secret Manager runtime accessor role, plus optional Firestore (`roles/datastore.user`), BigQuery (`roles/bigquery.dataEditor`, `roles/bigquery.jobUser`), and Google Cloud Model Armor (`roles/modelarmor.user`) bindings

```bash
export GCP_PROJECT_ID="your-gcp-project-id"
export GITHUB_REPO="your-org/ellanga"

# Optional native GCP integrations (default: false)
export ENABLE_GCP_FIRESTORE="false"
export ENABLE_GCP_BIGQUERY="false"
export ENABLE_MODEL_ARMOR="false"

./infra/gcp/setup_wif.sh
```

## 3. Create Required Secret Manager Secrets

```bash
printf '%s' "${GEMINI_API_KEY}" | gcloud secrets create GEMINI_API_KEY \
  --data-file=- --replication-policy=automatic --project="${GCP_PROJECT_ID}"

openssl rand -hex 32 | gcloud secrets create EDGE_HMAC_SECRET \
  --data-file=- --replication-policy=automatic --project="${GCP_PROJECT_ID}"

openssl rand -hex 32 | gcloud secrets create ALERT_SIGNING_SECRET \
  --data-file=- --replication-policy=automatic --project="${GCP_PROJECT_ID}"
```

## 4. Deploy to Cloud Run (Gen2, `asia-south1`)

Run [`deploy_cloud_run.sh`](./deploy_cloud_run.sh) to build the 2-stage `Dockerfile`, push to Artifact Registry, deploy Cloud Run Gen2 (`2 vCPU`, `2 GiB RAM`, port `8080`), bind Secret Manager secrets, update `ELLANGA_A2A_BASE_URL`, and smoke-test `/api/health` and `/.well-known/agent-card.json`:

```bash
export GCP_PROJECT_ID="your-gcp-project-id"
./infra/gcp/deploy_cloud_run.sh
```

To build locally with Docker instead of Cloud Build:

```bash
BUILD_MODE=local GCP_PROJECT_ID="your-gcp-project-id" ./infra/gcp/deploy_cloud_run.sh
```

## 5. Local Docker & Optional Offline Village Gateway (`gemma4:e2b`)

### Single-Origin Container (`:8080`)

```bash
docker compose up --build
curl -s http://localhost:8080/api/health
```

### With Optional Local Ollama Village Gateway (`gemma4:e2b`)

```bash
ENABLE_OLLAMA_GATEWAY=true docker compose --profile offline-gateway up --build -d
docker compose exec ollama-village-gateway ollama pull gemma4:e2b
```
