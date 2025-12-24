param(
  [Parameter(Position=0, Mandatory=$true)]
  [string]$Target
)

$ErrorActionPreference = "Stop"

function Assert-Venv {
  if (-not (Test-Path ".venv\\Scripts\\python.exe")) {
    throw "Missing .venv. Run: make venv"
  }
}

switch ($Target) {
  "venv" {
    if (-not (Test-Path ".venv\\Scripts\\python.exe")) {
      py -3.11 -m venv .venv
    }
    .venv\Scripts\python.exe -m pip install -U pip
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    Write-Host "Created venv at .venv (Python 3.11)"
  }
  "run" {
    Assert-Venv
    .venv\Scripts\ddtrace-run.exe .venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8080
  }
  "traffic" {
    Assert-Venv
    $baseUrl = $env:APP_PUBLIC_URL
    if ([string]::IsNullOrWhiteSpace($baseUrl)) { $baseUrl = "http://localhost:8080" }
    .venv\Scripts\python.exe scripts\traffic_generator.py --base-url $baseUrl
  }
  "provision-dd" {
    Assert-Venv
    .venv\Scripts\python.exe scripts\datadog_provision.py
  }
  "export-dd" {
    Assert-Venv
    .venv\Scripts\python.exe scripts\datadog_export.py
  }
  "replay-webhooks" {
    Assert-Venv
    .venv\Scripts\python.exe scripts\webhook_replayer.py --only-alerting
  }
  default {
    throw "Unknown target '$Target'. Supported: venv, run, traffic, provision-dd, export-dd, replay-webhooks"
  }
}
