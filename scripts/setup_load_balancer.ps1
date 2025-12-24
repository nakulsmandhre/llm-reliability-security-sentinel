param(
  [Parameter(Mandatory=$true)][string]$ProjectId,
  [string]$Region = "us-central1",
  [string]$ServiceName = "llm-sentinel"
)

$ErrorActionPreference = "Stop"
gcloud config set project $ProjectId | Out-Null

# Avoid interactive prompts
$env:CLOUDSDK_CORE_DISABLE_PROMPTS = "1"

Write-Host "Ensuring Compute Engine API is enabled..."
gcloud services enable compute.googleapis.com | Out-Null

$neg = "$ServiceName-neg"
# Use a classic external HTTP LB resource set (suffix -ext) to avoid EXTERNAL_MANAGED quirks.
$backend = "$ServiceName-backend-ext"
$urlMap = "$ServiceName-urlmap-ext"
$proxy = "$ServiceName-http-proxy-ext"
$ipName = "$ServiceName-ip-ext"
$fwd = "$ServiceName-http-fr-ext"

Write-Host "Creating serverless NEG (if missing)..."
gcloud compute network-endpoint-groups describe $neg --region $Region | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud compute network-endpoint-groups create $neg --region $Region --network-endpoint-type=serverless --cloud-run-service=$ServiceName | Out-Null
}

Write-Host "Creating backend service (if missing)..."
gcloud compute backend-services describe $backend --global | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud compute backend-services create $backend --global --protocol=HTTP | Out-Null
}

Write-Host "Adding NEG backend (idempotent)..."
try {
  gcloud compute backend-services add-backend $backend --global --network-endpoint-group=$neg --network-endpoint-group-region=$Region | Out-Null
} catch { }

Write-Host "Creating URL map (if missing)..."
gcloud compute url-maps describe $urlMap | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud compute url-maps create $urlMap --default-service $backend | Out-Null
}

Write-Host "Creating target HTTP proxy (if missing)..."
gcloud compute target-http-proxies describe $proxy | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud compute target-http-proxies create $proxy --url-map $urlMap | Out-Null
}

Write-Host "Creating global IP (if missing)..."
gcloud compute addresses describe $ipName --global | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud compute addresses create $ipName --global | Out-Null
}
$ip = (gcloud compute addresses describe $ipName --global --format "value(address)")

Write-Host "Creating forwarding rule (if missing)..."
gcloud compute forwarding-rules describe $fwd --global | Out-Null
if ($LASTEXITCODE -ne 0) {
  gcloud compute forwarding-rules create $fwd --global --target-http-proxy=$proxy --ports=80 --address=$ipName | Out-Null
}

$lbUrl = "http://$ip"
New-Item -ItemType Directory -Force -Path ".runtime" | Out-Null
Set-Content -Path ".runtime/app_url_lb.txt" -Value $lbUrl
Write-Host "Load balancer URL: $lbUrl"
Write-Host "Wrote .runtime/app_url_lb.txt"
