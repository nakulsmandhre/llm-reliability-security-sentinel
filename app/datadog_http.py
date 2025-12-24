from __future__ import annotations

import time
from typing import Any

import httpx

from app.settings import Settings
from app.utils import async_retry


class DatadogHttp:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(5.0))

    async def aclose(self) -> None:
        await self._client.aclose()

    async def send_logs(self, events: list[dict[str, Any]]) -> None:
        if not self.settings.DD_API_KEY:
            return

        headers = {"DD-API-KEY": self.settings.DD_API_KEY, "Content-Type": "application/json"}

        async def _do() -> None:
            resp = await self._client.post(self.settings.dd_logs_intake, headers=headers, json=events)
            resp.raise_for_status()

        await async_retry(_do, attempts=3, retry_on=(httpx.HTTPError,))

    async def send_metrics(self, series: list[dict[str, Any]]) -> None:
        if not self.settings.DD_API_KEY:
            return
        url = f"{self.settings.dd_api_base}/api/v1/series"
        headers = {"DD-API-KEY": self.settings.DD_API_KEY, "Content-Type": "application/json"}
        payload = {"series": series}

        async def _do() -> None:
            resp = await self._client.post(url, headers=headers, json=payload)
            resp.raise_for_status()

        await async_retry(_do, attempts=3, retry_on=(httpx.HTTPError,))

    def metric_point(self, metric: str, value: float, tags: list[str] | None = None, mtype: str = "gauge") -> dict[str, Any]:
        return {
            "metric": metric,
            "type": mtype,
            "points": [[int(time.time()), float(value)]],
            "tags": tags or [],
        }

