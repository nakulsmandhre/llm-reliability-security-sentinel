# LLM Reliability & Security Sentinel

LLM Reliability & Security Sentinel is a small, production-grade FastAPI service that calls Vertex AI Gemini and emits end-to-end reliability + security signals into Datadog (LLM Observability, logs, custom metrics, monitors, SLOs, dashboard, and webhook-driven action items). The innovative part: it makes LLM-specific failure modes (token/cost spikes, prompt injection, PII leakage) reproducible on demand with deterministic request modes, then automatically turns detections into response workflows (Cases) via Datadog APIs without any UI clicking.

Datadog Organization Name: `SlingShot Partners`

## Local Run (Python 3.11)

```powershell
$env:Path = \"$pwd;$env:Path\"  # enables `make` shim on Windows
make venv
Copy-Item .env.example .env
make run
```

Open:
- `http://localhost:8080/`
- `http://localhost:8080/healthz`

## Try It Out

- Demo (Cloud Run): `https://llm-sentinel-dlzye4vzqq-uc.a.run.app/`
- Health (public): `http://34.160.242.170/healthz`
- Datadog dashboard: `https://app.us5.datadoghq.com/dashboard/35x-qis-zfj`
- Source repo: `https://github.com/nakulsmandhre/llm-reliability-security-sentinel`

## Cloud Run Deploy

Prereq:
- `gcloud auth login`
- `gcloud auth application-default login`

```powershell
.\scripts\gcp_bootstrap.ps1 -ProjectId $env:GCP_PROJECT_ID -Region us-central1
.\scripts\deploy_cloud_run.ps1 -ProjectId $env:GCP_PROJECT_ID -Region us-central1
.\scripts\setup_load_balancer.ps1 -ProjectId $env:GCP_PROJECT_ID -Region us-central1
```

The deploy script writes the Cloud Run URL to `.runtime/app_url.txt`. The load balancer script writes the public URL to `.runtime/app_url_lb.txt`. Use the LB URL as `APP_PUBLIC_URL` for strict `GET /healthz` forwarding.

## Datadog Provision (API-only, No UI)

```powershell
make provision-dd
```

Creates/updates:
- Webhook integration `webhook-llm-sentinel` (POST `${APP_PUBLIC_URL}/dd/webhook`, header `X-Webhook-Token`)
- Case project `Sentinel Security`
- 5 monitors, 2 monitor-based SLOs, and 1 dashboard `LLM Reliability & Security Sentinel`

IDs are saved to `datadog/ids.json`.

## Generate Traffic (Triggers Monitors)

```powershell
make traffic
```

If you need to quickly create Cases from currently-alerting monitors (useful for recording), run:

```powershell
make replay-webhooks
```

## Export JSON (For Submission)

```powershell
make export-dd
```

Writes:
- `datadog_exports/monitors.json`
- `datadog_exports/slos.json`
- `datadog_exports/dashboard.json`
- `datadog_exports/webhook_integration.json`
- `datadog_exports/case_project.json`

## Pricing Note

Estimated cost is computed from an approximate static table in `app/llm.py` and token estimates (chars/4). This is intentionally simple for the challenge demo.
