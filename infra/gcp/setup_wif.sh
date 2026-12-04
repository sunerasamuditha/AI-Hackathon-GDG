#!/usr/bin/env bash
# =============================================================================
# Ellanga — GCP Workload Identity Federation (WIF) & Least-Privilege IAM Setup
#
# Configures keyless GitHub Actions OIDC authentication, Artifact Registry,
# Cloud Run runtime service account, Secret Manager access, and optional
# Firestore / BigQuery / Model Armor IAM roles in `asia-south1`.
#
# Zero hardcoded secrets or project IDs — supply required environment variables.
#
# Usage:
#   GCP_PROJECT_ID="my-gcp-project" \
#   GITHUB_REPO="owner/ellanga" \
#   ./infra/gcp/setup_wif.sh
# =============================================================================

set -euo pipefail

: "${GCP_PROJECT_ID:?Set GCP_PROJECT_ID (e.g., export GCP_PROJECT_ID=my-project)}"
: "${GITHUB_REPO:?Set GITHUB_REPO in owner/repo format (e.g., export GITHUB_REPO=org/ellanga)}"

GCP_REGION="${GCP_REGION:-asia-south1}"
AR_REPO_NAME="${AR_REPO_NAME:-ellanga}"
WIF_POOL_ID="${WIF_POOL_ID:-ellanga-github-pool}"
WIF_PROVIDER_ID="${WIF_PROVIDER_ID:-ellanga-github-oidc}"
DEPLOYER_SA_NAME="${DEPLOYER_SA_NAME:-ellanga-ci-deployer}"
RUNTIME_SA_NAME="${RUNTIME_SA_NAME:-ellanga-runtime}"

ENABLE_GCP_FIRESTORE="${ENABLE_GCP_FIRESTORE:-false}"
ENABLE_GCP_BIGQUERY="${ENABLE_GCP_BIGQUERY:-false}"
ENABLE_MODEL_ARMOR="${ENABLE_MODEL_ARMOR:-false}"

DEPLOYER_SA_EMAIL="${DEPLOYER_SA_NAME}@${GCP_PROJECT_ID}.iam.gserviceaccount.com"
RUNTIME_SA_EMAIL="${RUNTIME_SA_NAME}@${GCP_PROJECT_ID}.iam.gserviceaccount.com"

echo "==> Setting active gcloud project: ${GCP_PROJECT_ID}"
gcloud config set project "${GCP_PROJECT_ID}" >/dev/null
PROJECT_NUMBER="$(gcloud projects describe "${GCP_PROJECT_ID}" --format='value(projectNumber)')"

echo "==> Enabling core GCP APIs..."
APIS=(
  "run.googleapis.com"
  "artifactregistry.googleapis.com"
  "cloudbuild.googleapis.com"
  "secretmanager.googleapis.com"
  "iam.googleapis.com"
  "iamcredentials.googleapis.com"
)
if [[ "${ENABLE_GCP_FIRESTORE}" == "true" ]]; then
  APIS+=("firestore.googleapis.com")
fi
if [[ "${ENABLE_GCP_BIGQUERY}" == "true" ]]; then
  APIS+=("bigquery.googleapis.com")
fi
if [[ "${ENABLE_MODEL_ARMOR}" == "true" ]]; then
  APIS+=("modelarmor.googleapis.com")
fi
gcloud services enable "${APIS[@]}" --project="${GCP_PROJECT_ID}"

echo "==> Ensuring Artifact Registry repository '${AR_REPO_NAME}' in ${GCP_REGION}..."
if ! gcloud artifacts repositories describe "${AR_REPO_NAME}" \
  --location="${GCP_REGION}" --project="${GCP_PROJECT_ID}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${AR_REPO_NAME}" \
    --repository-format=docker \
    --location="${GCP_REGION}" \
    --description="Ellanga Thirappane Digital Twin container images" \
    --project="${GCP_PROJECT_ID}"
fi

echo "==> Ensuring CI deployer & Cloud Run runtime service accounts..."
if ! gcloud iam service-accounts describe "${DEPLOYER_SA_EMAIL}" --project="${GCP_PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${DEPLOYER_SA_NAME}" \
    --display-name="Ellanga GitHub Actions WIF Deployer" \
    --project="${GCP_PROJECT_ID}"
fi

if ! gcloud iam service-accounts describe "${RUNTIME_SA_EMAIL}" --project="${GCP_PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${RUNTIME_SA_NAME}" \
    --display-name="Ellanga Cloud Run Runtime" \
    --project="${GCP_PROJECT_ID}"
fi

echo "==> Binding least-privilege IAM roles for CI deployer..."
for ROLE in "roles/run.admin" "roles/artifactregistry.writer" "roles/cloudbuild.builds.editor"; do
  gcloud projects add-iam-policy-binding "${GCP_PROJECT_ID}" \
    --member="serviceAccount:${DEPLOYER_SA_EMAIL}" \
    --role="${ROLE}" \
    --quiet >/dev/null
done

# Allow deployer SA to act ONLY as the dedicated runtime SA
gcloud iam service-accounts add-iam-policy-binding "${RUNTIME_SA_EMAIL}" \
  --member="serviceAccount:${DEPLOYER_SA_EMAIL}" \
  --role="roles/iam.serviceAccountUser" \
  --project="${GCP_PROJECT_ID}" \
  --quiet >/dev/null

echo "==> Binding least-privilege IAM roles for Cloud Run runtime SA..."
gcloud projects add-iam-policy-binding "${GCP_PROJECT_ID}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/secretmanager.secretAccessor" \
  --quiet >/dev/null

if [[ "${ENABLE_GCP_FIRESTORE}" == "true" ]]; then
  echo "    + Granting Firestore access (roles/datastore.user)"
  gcloud projects add-iam-policy-binding "${GCP_PROJECT_ID}" \
    --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
    --role="roles/datastore.user" \
    --quiet >/dev/null
fi

if [[ "${ENABLE_GCP_BIGQUERY}" == "true" ]]; then
  echo "    + Granting BigQuery telemetry audit access"
  for BQ_ROLE in "roles/bigquery.dataEditor" "roles/bigquery.jobUser"; do
    gcloud projects add-iam-policy-binding "${GCP_PROJECT_ID}" \
      --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
      --role="${BQ_ROLE}" \
      --quiet >/dev/null
  done
fi

if [[ "${ENABLE_MODEL_ARMOR}" == "true" ]]; then
  echo "    + Granting Google Cloud Model Armor sanitization role (roles/modelarmor.user)"
  gcloud projects add-iam-policy-binding "${GCP_PROJECT_ID}" \
    --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
    --role="roles/modelarmor.user" \
    --quiet >/dev/null
fi

echo "==> Configuring Workload Identity Pool '${WIF_POOL_ID}' & GitHub OIDC Provider..."
if ! gcloud iam workload-identity-pools describe "${WIF_POOL_ID}" \
  --location="global" --project="${GCP_PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam workload-identity-pools create "${WIF_POOL_ID}" \
    --location="global" \
    --display-name="Ellanga GitHub Actions WIF Pool" \
    --project="${GCP_PROJECT_ID}"
fi

if ! gcloud iam workload-identity-pools providers describe "${WIF_PROVIDER_ID}" \
  --workload-identity-pool="${WIF_POOL_ID}" \
  --location="global" --project="${GCP_PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam workload-identity-pools providers create-oidc "${WIF_PROVIDER_ID}" \
    --workload-identity-pool="${WIF_POOL_ID}" \
    --location="global" \
    --display-name="Ellanga GitHub OIDC" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition="assertion.repository == '${GITHUB_REPO}'" \
    --project="${GCP_PROJECT_ID}"
fi

WIF_MEMBER="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL_ID}/attribute.repository/${GITHUB_REPO}"

gcloud iam service-accounts add-iam-policy-binding "${DEPLOYER_SA_EMAIL}" \
  --project="${GCP_PROJECT_ID}" \
  --role="roles/iam.workloadIdentityUser" \
  --member="${WIF_MEMBER}" \
  --quiet >/dev/null

WIF_PROVIDER_RESOURCE="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL_ID}/providers/${WIF_PROVIDER_ID}"

cat <<EOF

=============================================================================
Ellanga WIF Setup Complete (Zero Static JSON Keys)
=============================================================================
Add these values to GitHub Actions repository variables/secrets:
  GCP_PROJECT_ID:      ${GCP_PROJECT_ID}
  GCP_REGION:          ${GCP_REGION}
  WIF_PROVIDER:        ${WIF_PROVIDER_RESOURCE}
  WIF_SERVICE_ACCOUNT: ${DEPLOYER_SA_EMAIL}
  RUNTIME_SA_EMAIL:    ${RUNTIME_SA_EMAIL}
=============================================================================
EOF
