#!/usr/bin/env bash
# Keep Live mode fresh even when nobody visits: Cloud Scheduler calls POST /api/live/refresh every 3 hours with a
# Google-signed OIDC token for the runtime service account (the app accepts no other caller). Safe to re-run:
# it creates the job, or updates it to the service's current URL.
#
#   GCP_PROJECT_ID=my-project bash infra/gcp/scheduler.sh
set -euo pipefail

PROJECT="${GCP_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${GCP_REGION:-asia-south1}"
SERVICE="${SERVICE_NAME:-ellanga}"
JOB="${SERVICE}-live-refresh"
SA="ellanga-runtime@${PROJECT}.iam.gserviceaccount.com"

URL="$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format='value(status.url)')"
gcloud services enable cloudscheduler.googleapis.com --project="$PROJECT"

ARGS=(--location="$REGION" --project="$PROJECT" --schedule="5 */3 * * *" --time-zone="Asia/Colombo"
  --http-method=POST --attempt-deadline=300s --uri="${URL}/api/live/refresh"
  --oidc-token-audience="${URL}" --oidc-service-account-email="${SA}")
if gcloud scheduler jobs describe "$JOB" --location="$REGION" --project="$PROJECT" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "$JOB" "${ARGS[@]}" --quiet
else
  gcloud scheduler jobs create http "$JOB" "${ARGS[@]}" --quiet
fi
echo "==> $JOB calls ${URL}/api/live/refresh at 5 minutes past every third hour (Asia/Colombo)."
echo "    Run it now: gcloud scheduler jobs run $JOB --location=$REGION --project=$PROJECT"
