from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx
from datadog_api_client import ApiClient, Configuration
from datadog_api_client.v1.api.dashboards_api import DashboardsApi
from datadog_api_client.v1.api.monitors_api import MonitorsApi
from datadog_api_client.v1.api.service_level_objectives_api import ServiceLevelObjectivesApi


ROOT = Path(__file__).resolve().parents[1]
IDS_PATH = ROOT / "datadog" / "ids.json"


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def dd_site() -> str:
    return env("DD_SITE", "datadoghq.com")


def dd_api_base() -> str:
    return f"https://api.{dd_site()}"


def dd_headers() -> dict[str, str]:
    return {
        "DD-API-KEY": env("DD_API_KEY"),
        "DD-APPLICATION-KEY": env("DD_APP_KEY"),
        "Content-Type": "application/json",
    }


def load_ids() -> dict[str, Any]:
    if IDS_PATH.exists():
        return json.loads(IDS_PATH.read_text(encoding="utf-8"))
    # Datadog monitor mentions use the pattern: @webhook-<integration_name>.
    # We keep monitor messages as @webhook-llm-sentinel, so the integration name must be "llm-sentinel".
    return {"webhook_name": "llm-sentinel", "webhook_id": None, "dashboard_id": None, "monitor_ids": {}, "slo_ids": {}, "case_project_id": None}


def save_ids(data: dict[str, Any]) -> None:
    IDS_PATH.parent.mkdir(parents=True, exist_ok=True)
    IDS_PATH.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def require_env() -> None:
    missing = [k for k in ["DD_API_KEY", "DD_APP_KEY", "DD_SITE"] if not env(k)]
    if missing:
        raise SystemExit(f"Missing required env vars: {', '.join(missing)}")
    if not env("APP_PUBLIC_URL"):
        raise SystemExit("Missing required env var: APP_PUBLIC_URL (set to Cloud Run URL or http://localhost:8080)")
    if not env("DD_WEBHOOK_TOKEN"):
        raise SystemExit("Missing required env var: DD_WEBHOOK_TOKEN")


def upsert_webhook_integration(*, name: str, url: str, token: str) -> dict[str, Any]:
    """
    Use datadog-api-client WebhooksIntegrationApi (works across sites).
    """
    from datadog_api_client.v1.api.webhooks_integration_api import WebhooksIntegrationApi  # type: ignore
    from datadog_api_client.v1.model.webhooks_integration import WebhooksIntegration  # type: ignore
    from datadog_api_client.v1.model.webhooks_integration_update_request import WebhooksIntegrationUpdateRequest  # type: ignore

    configuration = Configuration()
    configuration.api_key["apiKeyAuth"] = env("DD_API_KEY")
    configuration.api_key["appKeyAuth"] = env("DD_APP_KEY")
    configuration.server_variables["site"] = dd_site()

    with ApiClient(configuration) as api_client:
        api = WebhooksIntegrationApi(api_client)

        # If missing, create with minimal required fields (Datadog may reject some advanced fields on create).
        try:
            _ = api.get_webhooks_integration(webhook_name=name)
        except Exception:
            api.create_webhooks_integration(body=WebhooksIntegration(name=name, url=url, encode_as="json"))

        # Always ensure URL + header token are set (update is reliable).
        update = WebhooksIntegrationUpdateRequest(
            name=name,
            url=url,
            encode_as="json",
            custom_headers=f"X-Webhook-Token: {token}",
        )
        return api.update_webhooks_integration(webhook_name=name, body=update)  # type: ignore[return-value]


def delete_webhook_integration_if_exists(name: str) -> None:
    from datadog_api_client.v1.api.webhooks_integration_api import WebhooksIntegrationApi  # type: ignore

    configuration = Configuration()
    configuration.api_key["apiKeyAuth"] = env("DD_API_KEY")
    configuration.api_key["appKeyAuth"] = env("DD_APP_KEY")
    configuration.server_variables["site"] = dd_site()

    try:
        with ApiClient(configuration) as api_client:
            api = WebhooksIntegrationApi(api_client)
            api.delete_webhooks_integration(webhook_name=name)
    except Exception:
        pass

def upsert_case_project(*, name: str) -> str | None:
    url = f"{dd_api_base()}/api/v2/cases/projects"
    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(url, headers=dd_headers())
            resp.raise_for_status()
            data = resp.json().get("data", [])
            for proj in data:
                if proj.get("attributes", {}).get("name") == name:
                    return proj.get("id")

            # Cases projects require a short uppercase key and type "project".
            payload = {"data": {"type": "project", "attributes": {"name": name, "key": "SEN"}}}
            resp2 = client.post(url, headers=dd_headers(), json=payload)
            resp2.raise_for_status()
            return resp2.json().get("data", {}).get("id")
    except Exception as e:
        print(f"WARNING: Cases project provisioning skipped (Cases API not available?): {e}")
        return None


def monitor_message(*, severity: str, dashboard_link: str) -> str:
    runbook = "docs/runbook.md"
    return "\n".join(
        [
            "@webhook-llm-sentinel",
            f"Severity: **{severity}**",
            f"Runbook: {runbook}",
            f"Dashboard: {dashboard_link}",
            "Include `request_id` in debugging.",
            "",
        ]
    )


def build_monitors(env_name: str, dashboard_link: str) -> list[dict[str, Any]]:
    return [
        {
            "name": "LLM Sentinel - Latency p95 > 3s",
            "type": "metric alert",
            # Monitor query syntax for p95 uses the distribution prefix form.
            "query": f"avg(last_5m):p95:ml_obs.trace.duration{{ml_app:llm-sentinel,env:{env_name}}} > 3",
            "message": monitor_message(severity="high", dashboard_link=dashboard_link),
            "tags": [f"env:{env_name}", "service:llm-sentinel", "ml_app:llm-sentinel", "type:reliability"],
        },
        {
            "name": "LLM Sentinel - Error rate > 10%",
            "type": "query alert",
            # Some orgs reject the simple `sum(last_5m):A / sum(last_5m):B` form; this equivalent form validates.
            "query": f"avg(last_5m):(sum:ml_obs.trace.error{{ml_app:llm-sentinel,env:{env_name}}}.as_count() / sum:ml_obs.trace{{ml_app:llm-sentinel,env:{env_name}}}.as_count()) > 0.10",
            "message": monitor_message(severity="critical", dashboard_link=dashboard_link),
            "tags": [f"env:{env_name}", "service:llm-sentinel", "ml_app:llm-sentinel", "type:reliability"],
        },
        {
            "name": "LLM Sentinel - Token spike avg > 2500",
            "type": "metric alert",
            "query": f"avg(last_5m):ml_obs.span.llm.total.tokens{{ml_app:llm-sentinel,env:{env_name}}} > 2500",
            "message": monitor_message(severity="high", dashboard_link=dashboard_link),
            "tags": [f"env:{env_name}", "service:llm-sentinel", "ml_app:llm-sentinel", "type:reliability"],
        },
        {
            "name": "LLM Sentinel - Prompt injection attempts",
            "type": "log alert",
            "query": 'logs("@signal_type:prompt_injection AND service:llm-sentinel").index("*").rollup("count").last("5m") > 0',
            "message": monitor_message(severity="critical", dashboard_link=dashboard_link),
            "tags": [f"env:{env_name}", "service:llm-sentinel", "type:security"],
        },
        {
            "name": "LLM Sentinel - PII leakage detected",
            "type": "log alert",
            "query": 'logs("@signal_type:pii_leak AND service:llm-sentinel").index("*").rollup("count").last("5m") > 0',
            "message": monitor_message(severity="critical", dashboard_link=dashboard_link),
            "tags": [f"env:{env_name}", "service:llm-sentinel", "type:security"],
        },
    ]


def build_dashboard(env_name: str) -> dict[str, Any]:
    title = "LLM Reliability & Security Sentinel"
    widgets: list[dict[str, Any]] = []

    widgets.append(
        {
            "definition": {
                "type": "timeseries",
                "title": "p95 LLM trace duration (s)",
                "show_legend": True,
                "legend_layout": "auto",
                "requests": [
                    {
                        "response_format": "timeseries",
                        "queries": [
                            {
                                "data_source": "metrics",
                                "name": "query1",
                                "query": f"p95:ml_obs.trace.duration{{ml_app:llm-sentinel,env:{env_name}}}",
                            }
                        ],
                    }
                ],
            }
        }
    )
    widgets.append(
        {
            "definition": {
                "type": "timeseries",
                "title": "Error rate (ml_obs.trace.error / ml_obs.trace)",
                "show_legend": True,
                "legend_layout": "auto",
                "requests": [
                    {
                        "response_format": "timeseries",
                        "queries": [
                            {
                                "data_source": "metrics",
                                "name": "query1",
                                "query": f"sum:ml_obs.trace.error{{ml_app:llm-sentinel,env:{env_name}}}.as_count()",
                            },
                            {
                                "data_source": "metrics",
                                "name": "query2",
                                "query": f"sum:ml_obs.trace{{ml_app:llm-sentinel,env:{env_name}}}.as_count()",
                            },
                        ],
                        "formulas": [{"formula": "query1 / query2"}],
                    }
                ],
            }
        }
    )
    widgets.append(
        {
            "definition": {
                "type": "timeseries",
                "title": "Total tokens",
                "show_legend": True,
                "legend_layout": "auto",
                "requests": [
                    {
                        "response_format": "timeseries",
                        "queries": [
                            {
                                "data_source": "metrics",
                                "name": "query1",
                                "query": f"avg:ml_obs.span.llm.total.tokens{{ml_app:llm-sentinel,env:{env_name}}}",
                            }
                        ],
                    }
                ],
            }
        }
    )
    widgets.append(
        {
            "definition": {
                "type": "timeseries",
                "title": "Estimated cost (fallback metric shown)",
                "show_legend": True,
                "legend_layout": "auto",
                "requests": [
                    {
                        "response_format": "timeseries",
                        "queries": [
                            {
                                "data_source": "metrics",
                                "name": "query1",
                                "query": f"avg:ml_obs.span.llm.estimated_cost{{ml_app:llm-sentinel,env:{env_name}}}",
                            }
                        ],
                    },
                    {
                        "response_format": "timeseries",
                        "queries": [
                            {
                                "data_source": "metrics",
                                "name": "query1",
                                "query": f"avg:sentinel.llm.estimated_cost_usd{{env:{env_name}}}",
                            }
                        ],
                    },
                ],
            }
        }
    )
    widgets.append(
        {
            "definition": {
                "type": "log_stream",
                "title": "Security signals",
                # Only show actual security detections (not all request logs) so the widget is visibly populated during demos.
                # NOTE: Some orgs don't index `env` as a log facet for custom HTTP-intake logs, so avoid env scoping here.
                "query": "service:llm-sentinel (@signal_type:prompt_injection OR @signal_type:pii_leak)",
            }
        }
    )
    widgets.append(
        {
            "definition": {
                "type": "note",
                "content": "\n".join(
                    [
                        "Action items (Cases):",
                        "- Search: `source:llm-sentinel`",
                        "- Cases home: https://app.us5.datadoghq.com/cases",
                        "- Monitors: https://app.us5.datadoghq.com/monitors/manage (filter `service:llm-sentinel`)",
                        "",
                        "Tip: use `request_id` from API responses to pivot into logs/traces.",
                    ]
                ),
                "background_color": "white",
                "font_size": "14",
                "text_align": "left",
                "vertical_align": "top",
                "show_tick": False,
                "tick_pos": "50%",
            }
        }
    )

    return {"title": title, "layout_type": "ordered", "widgets": widgets}


def add_slo_widgets(dashboard: dict[str, Any], *, latency_slo_id: str | None, reliability_slo_id: str | None) -> dict[str, Any]:
    widgets = list(dashboard.get("widgets") or [])
    if latency_slo_id:
        widgets.append(
            {
                "definition": {
                    "type": "slo",
                    "title": "LLM Latency SLO",
                    "slo_id": latency_slo_id,
                    "view_type": "detail",
                    "view_mode": "overall",
                    "time_windows": ["7d", "30d"],
                    "show_error_budget": True,
                }
            }
        )
    if reliability_slo_id:
        widgets.append(
            {
                "definition": {
                    "type": "slo",
                    "title": "LLM Reliability SLO",
                    "slo_id": reliability_slo_id,
                    "view_type": "detail",
                    "view_mode": "overall",
                    "time_windows": ["7d", "30d"],
                    "show_error_budget": True,
                }
            }
        )
    dashboard["widgets"] = widgets
    return dashboard


def upsert_by_name(items: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    for it in items:
        if it.get("name") == name or it.get("title") == name:
            return it
    return None


def _slo_id_from_response(res: Any) -> str | None:
    try:
        if hasattr(res, "to_dict"):
            res = res.to_dict()
        if isinstance(res, dict):
            data = res.get("data") or []
            if data and isinstance(data, list):
                return (data[0] or {}).get("id")
    except Exception:
        return None
    return None


def main() -> None:
    require_env()
    ids = load_ids()

    env_name = env("DD_ENV", "dev")
    app_url = env("APP_PUBLIC_URL").rstrip("/")
    dashboard_link = "<DASHBOARD_LINK_PLACEHOLDER>"

    # Monitor mentions are fixed as @webhook-llm-sentinel, which requires the integration name "llm-sentinel".
    ids["webhook_name"] = "llm-sentinel"
    webhook = upsert_webhook_integration(name=ids["webhook_name"], url=f"{app_url}/dd/webhook", token=env("DD_WEBHOOK_TOKEN"))
    ids["webhook_id"] = getattr(webhook, "name", None) or (webhook.get("name") if isinstance(webhook, dict) else None) or ids.get("webhook_id")
    # Best-effort cleanup: avoid ambiguity with a legacy name.
    delete_webhook_integration_if_exists("webhook-llm-sentinel")

    case_project_id = upsert_case_project(name="Sentinel Security")
    ids["case_project_id"] = case_project_id

    configuration = Configuration()
    configuration.api_key["apiKeyAuth"] = env("DD_API_KEY")
    configuration.api_key["appKeyAuth"] = env("DD_APP_KEY")
    configuration.server_variables["site"] = dd_site()

    with ApiClient(configuration) as api_client:
        monitors_api = MonitorsApi(api_client)
        dashboards_api = DashboardsApi(api_client)
        slo_api = ServiceLevelObjectivesApi(api_client)

        existing_dash = dashboards_api.list_dashboards(filter_shared=False).get("dashboards", [])
        dash_def = build_dashboard(env_name)
        existing = upsert_by_name(existing_dash, dash_def["title"])
        if existing and existing.get("id"):
            dash = dashboards_api.update_dashboard(existing.get("id"), body=dash_def)
        else:
            dash = dashboards_api.create_dashboard(body=dash_def)
        ids["dashboard_id"] = dash.get("id")

        if ids["dashboard_id"]:
            dashboard_link = f"{dd_api_base()}/dashboard/{ids['dashboard_id']}"

        existing_monitors = monitors_api.list_monitors() or []
        monitors = build_monitors(env_name, dashboard_link=dashboard_link)
        for m in monitors:
            found = upsert_by_name(existing_monitors, m["name"])
            if found and found.get("id"):
                updated = monitors_api.update_monitor(found["id"], body=m)
                ids["monitor_ids"][m["name"]] = updated.get("id")
            else:
                created = monitors_api.create_monitor(body=m)
                ids["monitor_ids"][m["name"]] = created.get("id")

        slo_defs = [
            {
                "name": "LLM Latency SLO",
                "description": "Latency p95 <= 3s",
                "monitor_ids": [ids["monitor_ids"]["LLM Sentinel - Latency p95 > 3s"]],
            },
            {
                "name": "LLM Reliability SLO",
                "description": "Error rate <= 10%",
                "monitor_ids": [ids["monitor_ids"]["LLM Sentinel - Error rate > 10%"]],
            },
        ]

        existing_slos = slo_api.list_slos().get("data", [])
        for slo_def in slo_defs:
            existing_slo = None
            for item in existing_slos:
                if item.get("name") == slo_def["name"]:
                    existing_slo = item
                    break
            body = {
                "name": slo_def["name"],
                "type": "monitor",
                "description": slo_def["description"],
                "monitor_ids": slo_def["monitor_ids"],
                "thresholds": [{"timeframe": "7d", "target": 99.0}, {"timeframe": "30d", "target": 99.0}],
                "tags": [f"env:{env_name}", "service:llm-sentinel"],
            }
            if existing_slo and existing_slo.get("id"):
                res = slo_api.update_slo(existing_slo["id"], body=body)
                ids["slo_ids"][slo_def["name"]] = _slo_id_from_response(res) or existing_slo["id"]
            else:
                res = slo_api.create_slo(body=body)
                ids["slo_ids"][slo_def["name"]] = _slo_id_from_response(res)

        # Update dashboard to include SLO widgets (after SLO IDs exist).
        if ids.get("dashboard_id"):
            updated_def = add_slo_widgets(
                dash_def,
                latency_slo_id=ids["slo_ids"].get("LLM Latency SLO"),
                reliability_slo_id=ids["slo_ids"].get("LLM Reliability SLO"),
            )
            try:
                dashboards_api.update_dashboard(ids["dashboard_id"], body=updated_def)
            except Exception as e:
                print(f"WARNING: Dashboard SLO widgets skipped: {e}")

    save_ids(ids)
    print(f"Wrote {IDS_PATH}")


if __name__ == "__main__":
    main()
