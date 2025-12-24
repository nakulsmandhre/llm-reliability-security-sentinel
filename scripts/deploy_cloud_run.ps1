param(
  [Parameter(Mandatory=$true)][string]$ProjectId,
  [string]$Region = "us-central1",
  [string]$ServiceName = "llm-sentinel",
  [string]$ArtifactRepo = "llm-sentinel",
  [string]$ServiceAccountName = "llm-sentinel-sa",
  [string]$ServiceAccountEmail = ""
)

$ErrorActionPreference = "Stop"

$repoRoot = Resolve-Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "..")
Set-Location $repoRoot

gcloud config set project $ProjectId | Out-Null

$saEmail = $ServiceAccountEmail
if ([string]::IsNullOrWhiteSpace($saEmail)) {
  $saEmail = "$ServiceAccountName@$ProjectId.iam.gserviceaccount.com"
} else {
  Write-Host "Using existing service account: $saEmail"
}
$image = "$Region-docker.pkg.dev/$ProjectId/$ArtifactRepo/${ServiceName}:latest"

function Add-EnvVar([hashtable]$h, [string]$k, [string]$v) {
  if ($null -ne $v -and $v.Trim().Length -gt 0) { $h[$k] = $v }
}

Write-Host "Preparing Cloud Run env vars from current shell..."
$envVars = @{}
Add-EnvVar $envVars "GCP_PROJECT_ID" $ProjectId
Add-EnvVar $envVars "GCP_REGION" $Region
Add-EnvVar $envVars "VERTEX_MODEL" $env:VERTEX_MODEL
Add-EnvVar $envVars "DD_API_KEY" $env:DD_API_KEY
Add-EnvVar $envVars "DD_APP_KEY" $env:DD_APP_KEY
Add-EnvVar $envVars "DD_SITE" $env:DD_SITE
Add-EnvVar $envVars "DD_SERVICE" $env:DD_SERVICE
Add-EnvVar $envVars "DD_ENV" $env:DD_ENV
Add-EnvVar $envVars "DD_VERSION" $env:DD_VERSION
Add-EnvVar $envVars "DD_LLMOBS_ENABLED" $env:DD_LLMOBS_ENABLED
Add-EnvVar $envVars "DD_LLMOBS_AGENTLESS_ENABLED" $env:DD_LLMOBS_AGENTLESS_ENABLED
Add-EnvVar $envVars "DD_LLMOBS_ML_APP" $env:DD_LLMOBS_ML_APP
Add-EnvVar $envVars "DD_WEBHOOK_TOKEN" $env:DD_WEBHOOK_TOKEN
Add-EnvVar $envVars "REQUEST_TIMEOUT_S" $env:REQUEST_TIMEOUT_S
Add-EnvVar $envVars "MAX_OUTPUT_TOKENS" $env:MAX_OUTPUT_TOKENS

$envArg = ($envVars.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ","

Write-Host "Building image with Cloud Build..."
gcloud builds submit --tag $image | Out-Null

Write-Host "Deploying to Cloud Run..."
gcloud run deploy $ServiceName `
  --image $image `
  --region $Region `
  --platform managed `
  --allow-unauthenticated `
  --service-account $saEmail `
  --port 8080 `
  --timeout 60 `
  --set-env-vars $envArg | Out-Null
if ($LASTEXITCODE -ne 0) {
  throw "Cloud Run deploy failed (see gcloud output above)."
}

$url = (gcloud run services describe $ServiceName --region $Region --format "value(status.url)")
New-Item -ItemType Directory -Force -Path ".runtime" | Out-Null
Set-Content -Path ".runtime/app_url.txt" -Value $url
$env:APP_PUBLIC_URL = $url
Write-Host "Cloud Run URL: $url"
Write-Host "Wrote .runtime/app_url.txt and set APP_PUBLIC_URL in this shell."
