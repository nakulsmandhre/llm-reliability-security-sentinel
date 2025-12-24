param(
  [Parameter(Mandatory=$true)][string]$ProjectId,
  [string]$Region = "us-central1",
  [string]$ArtifactRepo = "llm-sentinel",
  [string]$ServiceAccountName = "llm-sentinel-sa",
  [string]$ServiceAccountEmail = ""
)

$ErrorActionPreference = "Stop"

gcloud config set project $ProjectId | Out-Null

Write-Host "Enabling required APIs..."
gcloud services enable run.googleapis.com artifactregistry.googleapis.com aiplatform.googleapis.com iam.googleapis.com cloudbuild.googleapis.com compute.googleapis.com | Out-Null

Write-Host "Creating Artifact Registry repo (if missing)..."
gcloud artifacts repositories describe $ArtifactRepo --location $Region | Out-Null
if ($LASTEXITCODE -ne 0) {
  Write-Host "Repo not found; creating $ArtifactRepo in $Region..."
  gcloud artifacts repositories create $ArtifactRepo --repository-format=docker --location $Region --description "LLM Sentinel images" | Out-Null
}

Write-Host "Creating Cloud Run service account (if missing)..."
$saEmail = $ServiceAccountEmail
if ([string]::IsNullOrWhiteSpace($saEmail)) {
  $saEmail = "$ServiceAccountName@$ProjectId.iam.gserviceaccount.com"
  gcloud iam service-accounts describe $saEmail | Out-Null
  if ($LASTEXITCODE -ne 0) {
    gcloud iam service-accounts create $ServiceAccountName --display-name "LLM Sentinel Cloud Run" | Out-Null
  }
} else {
  Write-Host "Using existing service account: $saEmail"
}

Write-Host "Granting least-privilege roles..."
gcloud projects add-iam-policy-binding $ProjectId --member "serviceAccount:$saEmail" --role "roles/aiplatform.user" | Out-Null

# Ensure the current deployer can impersonate the Cloud Run service account (required for `gcloud run deploy --service-account`).
$activeAccount = (gcloud config get-value account 2>$null)
if (-not [string]::IsNullOrWhiteSpace($activeAccount)) {
  Write-Host "Granting roles/iam.serviceAccountUser to deployer: $activeAccount"
  gcloud iam service-accounts add-iam-policy-binding $saEmail --member "user:$activeAccount" --role "roles/iam.serviceAccountUser" | Out-Null
}

# Cloud Build needs to fetch source and push images.
$projectNumber = (gcloud projects describe $ProjectId --format "value(projectNumber)")
if ([string]::IsNullOrWhiteSpace($projectNumber)) {
  throw "Failed to resolve projectNumber for $ProjectId"
}
$cloudBuildSa = "$projectNumber@cloudbuild.gserviceaccount.com"
Write-Host "Ensuring Cloud Build permissions for: $cloudBuildSa"
gcloud projects add-iam-policy-binding $ProjectId --member "serviceAccount:$cloudBuildSa" --role "roles/artifactregistry.writer" | Out-Null
gcloud projects add-iam-policy-binding $ProjectId --member "serviceAccount:$cloudBuildSa" --role "roles/storage.objectAdmin" | Out-Null

# Some projects run builds under the compute default SA; ensure it can read the Cloud Build staging objects too.
Write-Host "Ensuring GCS object read for: $saEmail"
gcloud projects add-iam-policy-binding $ProjectId --member "serviceAccount:$saEmail" --role "roles/storage.objectViewer" | Out-Null
gcloud projects add-iam-policy-binding $ProjectId --member "serviceAccount:$saEmail" --role "roles/storage.objectAdmin" | Out-Null
gcloud projects add-iam-policy-binding $ProjectId --member "serviceAccount:$saEmail" --role "roles/artifactregistry.writer" | Out-Null
gcloud projects add-iam-policy-binding $ProjectId --member "serviceAccount:$saEmail" --role "roles/logging.logWriter" | Out-Null

Write-Host "Done. Service account: $saEmail"
