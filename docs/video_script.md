# 3-minute walkthrough script (screen recording)

This script is designed to explicitly cover:
1) observability strategy, 2) detection rules rationale, 3) innovation, 4) challenges.

## 0:00–0:20 — What it is + innovation
- Show `README.md`.
- Say: “LLM Reliability & Security Sentinel is a small FastAPI service that calls Vertex AI Gemini and turns LLM-specific failure modes into repeatable, measurable signals in Datadog.”
- Say: “The innovation is *deterministic demo modes*—latency, errors, token/cost spikes, prompt injection, and PII leakage—so you can reliably test monitors, SLOs, and response automation in minutes.”

## 0:20–0:55 — Observability strategy (what signals and why)
- Show the four pillars on screen (README section or say it while showing the app):
  - LLM Observability (traces): latency + errors for LLM calls
  - Structured JSON logs (agentless intake): request start/end + security detections
  - Custom metrics (agentless): HTTP counts/latency/errors + security counters + cost fallback
  - Automated response: webhook → dedupe → Cases with runbook links
- Call out: request correlation via `request_id` (returned to client and logged).

## 0:55–1:35 — Live API demo (prove signals exist)
- Show `GET /healthz` via LB URL from `.runtime/app_url_lb.txt` (strict `/healthz`).
- Open `GET /` test page and run:
  - `mode=normal`: point at `request_id`, tokens, estimated cost
  - `mode=slow`: “forces LLM trace duration > 3s”
  - `mode=error`: “creates LLM trace error + HTTP 500”
  - `mode=token_spike`: “pushes total tokens > 2500”
  - `mode=prompt_injection` + `mode=pii_leak`: “emits security logs and increments `sentinel.security.signals`”

## 1:35–2:25 — Detection rules (thought process + thresholds)
- Open Monitors list filtered by `service:llm-sentinel`.
- For each monitor, explain the *why* in one sentence:
  1) Latency p95 `ml_obs.trace.duration` > 3s: “protects user experience”
  2) Error-rate ratio `ml_obs.trace.error / ml_obs.trace` > 10%: “catches provider/auth regressions fast”
  3) Tokens `ml_obs.span.llm.total.tokens` > 2500: “catches prompt bloat and runaway outputs”
  4) Prompt injection log monitor: “detect suspicious instructions like ‘ignore previous’”
  5) PII leakage log monitor: “detects sensitive patterns; demo uses clearly labeled FAKE PII”
- Mention SLOs: “Latency SLO and Reliability SLO are monitor-based so they directly measure what we alert on.”

## 2:25–2:45 — Response automation (actionable items)
- Say: “When a monitor triggers, Datadog calls `/dd/webhook` with an auth token.”
- Show: `make replay-webhooks` to force creation for recording, and open Datadog Cases.
- Point out: dedupe window (15 minutes) and runbook link in the Case body.

## 2:45–3:00 — Challenges + exports
- Say (challenges): “Two real-world issues came up: provider model availability by region and ensuring logs/metrics are agentless and still queryable. The app includes model/location fallback and a cost metric fallback.”
- Show `datadog_exports/` and say: “These JSON exports are the exact monitors, SLOs, dashboard, webhook integration, and case project created via API—submission-ready.”
