#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="${1:-${GCP_PROJECT_ID:-}}"
REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-llm-sentinel}"
ARTIFACT_REPO="${ARTIFACT_REPO:-llm-sentinel}"
SERVICE_ACCOUNT_NAME="${SERVICE_ACCOUNT_NAME:-llm-sentinel-sa}"
SERVICE_ACCOUNT_EMAIL="${SERVICE_ACCOUNT_EMAIL:-}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Usage: ./scripts/deploy_cloud_run.sh <GCP_PROJECT_ID> (or set GCP_PROJECT_ID)" >&2
  exit 1
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

gcloud config set project "${PROJECT_ID}" >/dev/null

SA_EMAIL="${SERVICE_ACCOUNT_EMAIL:-}"
if [[ -z "${SA_EMAIL}" ]]; then
  SA_EMAIL="${SERVICE_ACCOUNT_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
else
  echo "Using existing service account: ${SA_EMAIL}"
fi
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${ARTIFACT_REPO}/${SERVICE_NAME}:latest"

echo "Building image with Cloud Build..."
gcloud builds submit --tag "${IMAGE}" >/dev/null

echo "Deploying to Cloud Run..."
ENV_VARS=(
  "GCP_PROJECT_ID=${PROJECT_ID}"
  "GCP_REGION=${REGION}"
  "VERTEX_MODEL=${VERTEX_MODEL:-gemini-1.5-flash}"
  "DD_SITE=${DD_SITE:-datadoghq.com}"
  "DD_SERVICE=${DD_SERVICE:-llm-sentinel}"
  "DD_ENV=${DD_ENV:-dev}"
  "DD_VERSION=${DD_VERSION:-0.1.0}"
  "DD_LLMOBS_ENABLED=${DD_LLMOBS_ENABLED:-1}"
  "DD_LLMOBS_AGENTLESS_ENABLED=${DD_LLMOBS_AGENTLESS_ENABLED:-1}"
  "DD_LLMOBS_ML_APP=${DD_LLMOBS_ML_APP:-llm-sentinel}"
  "DD_WEBHOOK_TOKEN=${DD_WEBHOOK_TOKEN:-change-me}"
  "REQUEST_TIMEOUT_S=${REQUEST_TIMEOUT_S:-30}"
  "MAX_OUTPUT_TOKENS=${MAX_OUTPUT_TOKENS:-512}"
)
if [[ -n "${DD_API_KEY:-}" ]]; then ENV_VARS+=("DD_API_KEY=${DD_API_KEY}"); fi
if [[ -n "${DD_APP_KEY:-}" ]]; then ENV_VARS+=("DD_APP_KEY=${DD_APP_KEY}"); fi

gcloud run deploy "${SERVICE_NAME}" \
  --image "${IMAGE}" \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --service-account "${SA_EMAIL}" \
  --port 8080 \
  --timeout 60 \
  --set-env-vars "$(IFS=, ; echo "${ENV_VARS[*]}")" >/dev/null

URL="$(gcloud run services describe "${SERVICE_NAME}" --region "${REGION}" --format 'value(status.url)')"
mkdir -p .runtime
echo "${URL}" > .runtime/app_url.txt
export APP_PUBLIC_URL="${URL}"
echo "Cloud Run URL: ${URL}"
echo "Wrote .runtime/app_url.txt and exported APP_PUBLIC_URL in this shell."
