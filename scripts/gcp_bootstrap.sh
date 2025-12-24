#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="${1:-${GCP_PROJECT_ID:-}}"
REGION="${GCP_REGION:-us-central1}"
ARTIFACT_REPO="${ARTIFACT_REPO:-llm-sentinel}"
SERVICE_ACCOUNT_NAME="${SERVICE_ACCOUNT_NAME:-llm-sentinel-sa}"
SERVICE_ACCOUNT_EMAIL="${SERVICE_ACCOUNT_EMAIL:-}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Usage: ./scripts/gcp_bootstrap.sh <GCP_PROJECT_ID> (or set GCP_PROJECT_ID)" >&2
  exit 1
fi

gcloud config set project "${PROJECT_ID}" >/dev/null

echo "Enabling required APIs..."
gcloud services enable run.googleapis.com artifactregistry.googleapis.com aiplatform.googleapis.com iam.googleapis.com cloudbuild.googleapis.com compute.googleapis.com >/dev/null

echo "Creating Artifact Registry repo (if missing)..."
if ! gcloud artifacts repositories describe "${ARTIFACT_REPO}" --location "${REGION}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${ARTIFACT_REPO}" --repository-format=docker --location "${REGION}" --description "LLM Sentinel images" >/dev/null
fi

echo "Creating Cloud Run service account (if missing)..."
SA_EMAIL="${SERVICE_ACCOUNT_EMAIL:-}"
if [[ -z "${SA_EMAIL}" ]]; then
  SA_EMAIL="${SERVICE_ACCOUNT_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
  if ! gcloud iam service-accounts describe "${SA_EMAIL}" >/dev/null 2>&1; then
    gcloud iam service-accounts create "${SERVICE_ACCOUNT_NAME}" --display-name "LLM Sentinel Cloud Run" >/dev/null
  fi
else
  echo "Using existing service account: ${SA_EMAIL}"
fi

echo "Granting least-privilege roles..."
gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member "serviceAccount:${SA_EMAIL}" --role "roles/aiplatform.user" >/dev/null

# Ensure the current deployer can impersonate the Cloud Run service account.
ACTIVE_ACCOUNT="$(gcloud config get-value account 2>/dev/null || true)"
if [[ -n "${ACTIVE_ACCOUNT}" ]]; then
  echo "Granting roles/iam.serviceAccountUser to deployer: ${ACTIVE_ACCOUNT}"
  gcloud iam service-accounts add-iam-policy-binding "${SA_EMAIL}" --member "user:${ACTIVE_ACCOUNT}" --role "roles/iam.serviceAccountUser" >/dev/null
fi

# Cloud Build needs to fetch source and push images.
PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format 'value(projectNumber)')"
if [[ -z "${PROJECT_NUMBER}" ]]; then
  echo "Failed to resolve projectNumber for ${PROJECT_ID}" >&2
  exit 1
fi
CLOUDBUILD_SA="${PROJECT_NUMBER}@cloudbuild.gserviceaccount.com"
echo "Ensuring Cloud Build permissions for: ${CLOUDBUILD_SA}"
gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member "serviceAccount:${CLOUDBUILD_SA}" --role "roles/artifactregistry.writer" >/dev/null
gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member "serviceAccount:${CLOUDBUILD_SA}" --role "roles/storage.objectAdmin" >/dev/null

# Some projects run builds under the compute default SA; ensure it can read the Cloud Build staging objects too.
echo "Ensuring GCS object read for: ${SA_EMAIL}"
gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member "serviceAccount:${SA_EMAIL}" --role "roles/storage.objectViewer" >/dev/null
gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member "serviceAccount:${SA_EMAIL}" --role "roles/storage.objectAdmin" >/dev/null
gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member "serviceAccount:${SA_EMAIL}" --role "roles/artifactregistry.writer" >/dev/null
gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member "serviceAccount:${SA_EMAIL}" --role "roles/logging.logWriter" >/dev/null

echo "Done. Service account: ${SA_EMAIL}"
