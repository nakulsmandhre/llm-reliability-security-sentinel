from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

import httpx


ROOT = Path(__file__).resolve().parents[1]


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def dd_site() -> str:
    return env("DD_SITE", "datadoghq.com")


def dd_api_base() -> str:
    return f"https://api.{dd_site()}"


def dd_app_base() -> str:
    # Datadog app UI base. Works for "us5.datadoghq.com" -> "app.us5.datadoghq.com".
    return f"https://app.{dd_site()}"


def dd_headers() -> dict[str, str]:
    return {
        "DD-API-KEY": env("DD_API_KEY"),
        "DD-APPLICATION-KEY": env("DD_APP_KEY"),
        "Content-Type": "application/json",
    }


def load_ids() -> dict[str, Any]:
    path = ROOT / "datadog" / "ids.json"
    return json.loads(path.read_text(encoding="utf-8"))


def require_env() -> None:
    missing = [k for k in ["DD_API_KEY", "DD_APP_KEY", "DD_SITE", "APP_PUBLIC_URL", "DD_WEBHOOK_TOKEN"] if not env(k)]
    if missing:
        raise SystemExit(f"Missing required env vars: {', '.join(missing)}")


def main() -> None:
    p = argparse.ArgumentParser(description="Replay current monitor states into /dd/webhook (useful if outgoing webhooks are blocked).")
    p.add_argument("--only-alerting", action="store_true", help="Only replay monitors currently in Alert/Warn/No Data.")
    args = p.parse_args()

    require_env()
    ids = load_ids()
    monitor_ids = [v for v in (ids.get("monitor_ids") or {}).values() if v]

    app_url = env("APP_PUBLIC_URL").rstrip("/")
    webhook_url = f"{app_url}/dd/webhook"
    token = env("DD_WEBHOOK_TOKEN")

    with httpx.Client(timeout=30.0) as client:
        for mid in monitor_ids:
            m = client.get(f"{dd_api_base()}/api/v1/monitor/{mid}", headers=dd_headers()).json()
            status = m.get("overall_state") or "Unknown"
            if args.only_alerting and status not in {"Alert", "Warn", "No Data"}:
                continue

            payload = {
                "monitor_id": mid,
                "alert_id": int(time.time()),
                "title": m.get("name") or f"Monitor {mid}",
                "message": m.get("message") or "",
                "url": f"{dd_app_base()}/monitors/{mid}",
                "status": status,
                "tags": m.get("tags") or [],
                "timeframe": "5m",
                "query": m.get("query") or "",
            }

            resp = client.post(webhook_url, headers={"X-Webhook-Token": token}, json=payload)
            print(f"replayed monitor_id={mid} status={status} -> {resp.status_code}")


if __name__ == "__main__":
    main()

