#!/usr/bin/env bash
# =============================================================================
# Ellanga — Production Cloud Run (Gen2, asia-south1) Deployment Script
#
# Builds the 2-stage production container (React 19 PWA + FastAPI/ADK/FastMCP)
# into Artifact Registry and deploys to Cloud Run gen2 with Secret Manager
# bindings for GEMINI_API_KEY, EDGE_HMAC_SECRET, and ALERT_SIGNING_SECRET.
#
# Zero hardcoded secrets or project IDs.
#
# Usage:
#   GCP_PROJECT_ID="my-gcp-project" ./infra/gcp/deploy_cloud_run.sh
# =============================================================================

set -euo pipefail

: "${GCP_PROJECT_ID:?Set GCP_PROJECT_ID (e.g., export GCP_PROJECT_ID=my-project)}"

GCP_REGION="${GCP_REGION:-asia-south1}"
SERVICE_NAME="${SERVICE_NAME:-ellanga}"
AR_REPO_NAME="${AR_REPO_NAME:-ellanga}"
RUNTIME_SA_NAME="${RUNTIME_SA_NAME:-ellanga-runtime}"
BUILD_MODE="${BUILD_MODE:-cloudbuild}" # cloudbuild | local

# Optional GCP native feature toggles
ENABLE_GCP_FIRESTORE="${ENABLE_GCP_FIRESTORE:-false}"
ENABLE_GCP_BIGQUERY="${ENABLE_GCP_BIGQUERY:-false}"
ENABLE_MODEL_ARMOR="${ENABLE_MODEL_ARMOR:-false}"
MODEL_ARMOR_TEMPLATE_ID="${MODEL_ARMOR_TEMPLATE_ID:-ellanga-safety-template}"
ALLOW_UNAUTHENTICATED="${ALLOW_UNAUTHENTICATED:-true}"

# Current late-2026 Gemini model defaults
ELLANGA_MODEL_PRIMARY="${ELLANGA_MODEL_PRIMARY:-gemini-4-hydrogen}"
ELLANGA_MODEL_ARBITRATOR="${ELLANGA_MODEL_ARBITRATOR:-gemini-4-neon}"
ELLANGA_MODEL_DECISION="${ELLANGA_MODEL_DECISION:-gemini-decision-1}"
ELLANGA_MODEL_LIVE="${ELLANGA_MODEL_LIVE:-gemini-3.8-live}"
ELLANGA_MODEL_TTS="${ELLANGA_MODEL_TTS:-gemini-3.8-flash-tts}"
ELLANGA_MODEL_EMBED="${ELLANGA_MODEL_EMBED:-gemini-embedding-2}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

GIT_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo "manual")"
IMAGE_TAG="${IMAGE_TAG:-${GIT_SHA}}"
IMAGE_URI="${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/${AR_REPO_NAME}/${SERVICE_NAME}:${IMAGE_TAG}"
RUNTIME_SA_EMAIL="${RUNTIME_SA_NAME}@${GCP_PROJECT_ID}.iam.gserviceaccount.com"

echo "==> Verifying required Secret Manager secrets exist (values never printed)..."
REQUIRED_SECRETS=("GEMINI_API_KEY" "EDGE_HMAC_SECRET" "ALERT_SIGNING_SECRET")
MISSING_SECRETS=()
for SECRET_NAME in "${REQUIRED_SECRETS[@]}"; do
  if ! gcloud secrets describe "${SECRET_NAME}" --project="${GCP_PROJECT_ID}" >/dev/null 2>&1; then
    MISSING_SECRETS+=("${SECRET_NAME}")
  fi
done

if (( ${#MISSING_SECRETS[@]} > 0 )); then
  echo "ERROR: Missing required Secret Manager secret(s): ${MISSING_SECRETS[*]}" >&2
  echo "Create each secret before deploying (never commit secret values):" >&2
  for S in "${MISSING_SECRETS[@]}"; do
    echo "  printf '%s' \"\$${S}\" | gcloud secrets create ${S} --data-file=- --replication-policy=automatic --project=${GCP_PROJECT_ID}" >&2
  done
  exit 1
fi

echo "==> Verifying evals/latest_report.json exists before container build..."
if [[ ! -f "${REPO_ROOT}/evals/latest_report.json" ]]; then
  echo "    Generating fresh evals/latest_report.json via uv..."
  (cd "${REPO_ROOT}" && uv run python evals/run_evals.py)
fi

echo "==> Building & pushing container image: ${IMAGE_URI} (mode=${BUILD_MODE})"
if [[ "${BUILD_MODE}" == "local" ]]; then
  gcloud auth configure-docker "${GCP_REGION}-docker.pkg.dev" --quiet
  docker build --platform linux/amd64 -t "${IMAGE_URI}" "${REPO_ROOT}"
  docker push "${IMAGE_URI}"
else
  gcloud builds submit "${REPO_ROOT}" \
    --tag "${IMAGE_URI}" \
    --project="${GCP_PROJECT_ID}" \
    --region="${GCP_REGION}"
fi

ENV_VARS=(
  "GCP_PROJECT_ID=${GCP_PROJECT_ID}"
  "GCP_LOCATION=${GCP_REGION}"
  "GOOGLE_GENAI_USE_VERTEXAI=false"
  "ELLANGA_MODEL_PRIMARY=${ELLANGA_MODEL_PRIMARY}"
  "ELLANGA_MODEL_ARBITRATOR=${ELLANGA_MODEL_ARBITRATOR}"
  "ELLANGA_MODEL_DECISION=${ELLANGA_MODEL_DECISION}"
  "ELLANGA_MODEL_LIVE=${ELLANGA_MODEL_LIVE}"
  "ELLANGA_MODEL_TTS=${ELLANGA_MODEL_TTS}"
  "ELLANGA_MODEL_EMBED=${ELLANGA_MODEL_EMBED}"
  "ENABLE_GCP_FIRESTORE=${ENABLE_GCP_FIRESTORE}"
  "ENABLE_GCP_BIGQUERY=${ENABLE_GCP_BIGQUERY}"
  "ENABLE_MODEL_ARMOR=${ENABLE_MODEL_ARMOR}"
  "MODEL_ARMOR_TEMPLATE_ID=${MODEL_ARMOR_TEMPLATE_ID}"
  "ENABLE_OLLAMA_GATEWAY=false"
  "ELLANGA_SQLITE_PATH=/tmp/ellanga_audit.db"
)
ENV_VARS_CSV="$(IFS=,; echo "${ENV_VARS[*]}")"

AUTH_FLAG="--no-allow-unauthenticated"
if [[ "${ALLOW_UNAUTHENTICATED}" == "true" ]]; then
  AUTH_FLAG="--allow-unauthenticated"
fi

echo "==> Deploying '${SERVICE_NAME}' to Cloud Run Gen2 in ${GCP_REGION}..."
gcloud run deploy "${SERVICE_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --region="${GCP_REGION}" \
  --image="${IMAGE_URI}" \
  --execution-environment=gen2 \
  --service-account="${RUNTIME_SA_EMAIL}" \
  --port=8080 \
  --cpu=2 \
  --memory=2Gi \
  --min-instances=0 \
  --max-instances=5 \
  --concurrency=40 \
  --timeout=300 \
  --set-env-vars="${ENV_VARS_CSV}" \
  --set-secrets="GEMINI_API_KEY=GEMINI_API_KEY:latest,EDGE_HMAC_SECRET=EDGE_HMAC_SECRET:latest,ALERT_SIGNING_SECRET=ALERT_SIGNING_SECRET:latest" \
  "${AUTH_FLAG}"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --region="${GCP_REGION}" \
  --format='value(status.url)')"

echo "==> Updating ELLANGA_A2A_BASE_URL & CORS origin to live Cloud Run URL: ${SERVICE_URL}"
gcloud run services update "${SERVICE_NAME}" \
  --project="${GCP_PROJECT_ID}" \
  --region="${GCP_REGION}" \
  --update-env-vars="ELLANGA_A2A_BASE_URL=${SERVICE_URL},ELLANGA_CORS_ORIGINS=${SERVICE_URL}" >/dev/null

echo "==> Running post-deploy smoke verification..."
if [[ "${ALLOW_UNAUTHENTICATED}" == "true" ]]; then
  curl -fsSL "${SERVICE_URL}/api/health" | head -c 400
  echo ""
  curl -fsSL "${SERVICE_URL}/.well-known/agent-card.json" | head -c 300
  echo ""
fi

echo "==> Deployment complete: ${SERVICE_URL}"
