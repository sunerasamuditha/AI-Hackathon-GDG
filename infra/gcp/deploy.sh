#!/usr/bin/env bash
# Build Ellanga with Cloud Build and deploy it to Cloud Run (one always-warm instance, Vertex AI via the
# runtime service account, API keys from Secret Manager). Secret values are never printed.
#
#   GCP_PROJECT_ID=my-project bash infra/gcp/deploy.sh
#
# Needs: the APIs and service account from infra/gcp/setup.sh, and these Secret Manager secrets:
#   GEMINI_API_KEY (Decisions API), GOOGLE_WEATHER_API_KEY, GOOGLE_MAPS_BROWSER_KEY, EDGE_HMAC_SECRET
set -euo pipefail

PROJECT="${GCP_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${GCP_REGION:-asia-south1}"
SERVICE="${SERVICE_NAME:-ellanga}"
REPO="${AR_REPO:-ellanga}"
SA="ellanga-runtime@${PROJECT}.iam.gserviceaccount.com"
TAG="$(date -u +%Y%m%d-%H%M%S)"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/${REPO}/${SERVICE}:${TAG}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

for s in GEMINI_API_KEY GOOGLE_WEATHER_API_KEY GOOGLE_MAPS_BROWSER_KEY EDGE_HMAC_SECRET; do
  gcloud secrets describe "$s" --project="$PROJECT" >/dev/null 2>&1 || { echo "Missing secret $s" >&2; exit 1; }
done
gcloud artifacts repositories describe "$REPO" --location="$REGION" --project="$PROJECT" >/dev/null 2>&1 ||
  gcloud artifacts repositories create "$REPO" --repository-format=docker --location="$REGION" --project="$PROJECT"
[[ -f evals/report.json ]] || GEMINI_API_KEY= GOOGLE_GENAI_USE_VERTEXAI=false uv run python evals/run_evals.py

echo "==> Building $IMAGE"
gcloud builds submit . --tag "$IMAGE" --project="$PROJECT" --region="$REGION" --machine-type=e2-highcpu-8 --quiet

echo "==> Deploying $SERVICE to Cloud Run ($REGION)"
gcloud run deploy "$SERVICE" \
  --project="$PROJECT" --region="$REGION" --image="$IMAGE" \
  --service-account="$SA" --allow-unauthenticated \
  --cpu=2 --memory=2Gi --min-instances=1 --max-instances=1 --concurrency=80 --timeout=300 --cpu-boost \
  --set-env-vars="GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=${PROJECT},GOOGLE_CLOUD_LOCATION=global,EE_PROJECT=${PROJECT},ELLANGA_STORE=firestore,ELLANGA_AI_DAILY_CALLS=1500" \
  --set-secrets="GEMINI_API_KEY=GEMINI_API_KEY:latest,GOOGLE_WEATHER_API_KEY=GOOGLE_WEATHER_API_KEY:latest,GOOGLE_MAPS_BROWSER_KEY=GOOGLE_MAPS_BROWSER_KEY:latest,EDGE_HMAC_SECRET=EDGE_HMAC_SECRET:latest" \
  --quiet

URL="$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format='value(status.url)')"
# The A2A agent card must advertise the public URL; CORS allows only this origin.
gcloud run services update "$SERVICE" --project="$PROJECT" --region="$REGION" \
  --update-env-vars="ELLANGA_PUBLIC_URL=${URL},ELLANGA_CORS_ORIGINS=${URL}" --quiet >/dev/null
echo "==> Live at ${URL}"
echo "    Remember: add ${URL}/* to the Maps browser key's allowed referrers."
