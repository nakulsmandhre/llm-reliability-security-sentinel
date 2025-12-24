# Runbook: LLM Reliability & Security Sentinel

## Monitor 1: Latency (p95 LLM trace duration > 3s)
1. Open dashboard and check `ml_obs.trace.duration` p95 trend.
2. Confirm spike is tied to `mode:slow` or real latency.
3. Check logs for slow requests: filter `service:llm-sentinel env:<env>` and inspect `latency_ms` + `request_id`.
4. Mitigate: reduce concurrency, increase timeouts carefully, validate Vertex region/model.

## Monitor 2: Error rate (> 10% over 5m)
1. Inspect error traces: `ml_obs.trace.error` and app logs `request.error`.
2. If triggered by demo mode, look for `Intentional demo error`.
3. Mitigate: verify env vars, Vertex auth, network egress, request timeout.

## Monitor 3: Token spike (avg total tokens > 2500)
1. Check which endpoint and mode is causing spikes (`mode:token_spike` expected).
2. Inspect LLM spans for `prompt_tokens`, `completion_tokens`, and prompt size.
3. Mitigate: cap `MAX_OUTPUT_TOKENS`, add prompt truncation, rate-limit.

## Monitor 4: Prompt injection attempts (log monitor)
1. Inspect security log events: `@signal_type:prompt_injection service:llm-sentinel`.
2. Use `request_id` to locate request start/end logs and inputs.
3. Mitigate: tighten prompt templates, add policy checks, blocklist patterns, require user auth.

## Monitor 5: PII leakage (log monitor)
1. Inspect security log events: `@signal_type:pii_leak service:llm-sentinel`.
2. Confirm synthetic label `FAKE` (demo) vs real.
3. Mitigate: add output redaction, structured output validation, post-processing filters.

