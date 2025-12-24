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
from datadog_api_client.v1.api.webhooks_integration_api import WebhooksIntegrationApi


ROOT = Path(__file__).resolve().parents[1]
IDS_PATH = ROOT / "datadog" / "ids.json"
EXPORT_DIR = ROOT / "datadog_exports"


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
    if not IDS_PATH.exists():
        raise SystemExit(f"Missing {IDS_PATH}; run scripts/datadog_provision.py first.")
    return json.loads(IDS_PATH.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    def _default(o: Any):
        if hasattr(o, "to_dict"):
            return o.to_dict()
        if hasattr(o, "model_dump"):
            return o.model_dump()
        if hasattr(o, "__dict__"):
            return o.__dict__
        return str(o)

    path.write_text(json.dumps(data, indent=2, sort_keys=True, default=_default), encoding="utf-8")


def export_webhook(name: str) -> Any:
    configuration = Configuration()
    configuration.api_key["apiKeyAuth"] = env("DD_API_KEY")
    configuration.api_key["appKeyAuth"] = env("DD_APP_KEY")
    configuration.server_variables["site"] = dd_site()
    with ApiClient(configuration) as api_client:
        api = WebhooksIntegrationApi(api_client)
        return api.get_webhooks_integration(webhook_name=name)


def export_case_project(project_id: str) -> Any:
    url = f"{dd_api_base()}/api/v2/cases/projects/{project_id}"
    with httpx.Client(timeout=20.0) as client:
        resp = client.get(url, headers=dd_headers())
        resp.raise_for_status()
        return resp.json()


def main() -> None:
    ids = load_ids()
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    configuration = Configuration()
    configuration.api_key["apiKeyAuth"] = env("DD_API_KEY")
    configuration.api_key["appKeyAuth"] = env("DD_APP_KEY")
    configuration.server_variables["site"] = dd_site()

    with ApiClient(configuration) as api_client:
        monitors_api = MonitorsApi(api_client)
        dashboards_api = DashboardsApi(api_client)
        slo_api = ServiceLevelObjectivesApi(api_client)

        monitor_ids = [v for v in (ids.get("monitor_ids") or {}).values() if v]
        monitors = [monitors_api.get_monitor(m_id) for m_id in monitor_ids]
        write_json(EXPORT_DIR / "monitors.json", monitors)

        slo_ids = [v for v in (ids.get("slo_ids") or {}).values() if v]
        slos = [slo_api.get_slo(s_id) for s_id in slo_ids]
        write_json(EXPORT_DIR / "slos.json", slos)

        dash_id = ids.get("dashboard_id")
        if dash_id:
            dash = dashboards_api.get_dashboard(dash_id)
            write_json(EXPORT_DIR / "dashboard.json", dash)

    webhook_name = ids.get("webhook_name", "llm-sentinel")
    write_json(EXPORT_DIR / "webhook_integration.json", export_webhook(webhook_name))

    if ids.get("case_project_id"):
        write_json(EXPORT_DIR / "case_project.json", export_case_project(ids["case_project_id"]))
    else:
        write_json(EXPORT_DIR / "case_project.json", {"warning": "case_project_id not set in datadog/ids.json"})

    print(f"Wrote exports to {EXPORT_DIR}")


if __name__ == "__main__":
    main()
