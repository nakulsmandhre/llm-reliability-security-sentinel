from __future__ import annotations

import json
import logging
from typing import Any

import anyio
import httpx
from datadog_api_client import ApiClient, Configuration

from app.settings import Settings
from app.utils import async_retry


class DatadogActions:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        self._dd_config: Configuration | None = None
        self._case_project_cache: dict[str, str] = {}
        self._dashboard_id_cache: str | None = None
        self._log = logging.getLogger("llm-sentinel")
        if self.settings.DD_API_KEY and self.settings.DD_APP_KEY:
            cfg = Configuration()
            cfg.api_key["apiKeyAuth"] = self.settings.DD_API_KEY
            cfg.api_key["appKeyAuth"] = self.settings.DD_APP_KEY
            cfg.server_variables["site"] = self.settings.DD_SITE
            self._dd_config = cfg

    async def aclose(self) -> None:
        await self._client.aclose()

    def _auth_headers(self) -> dict[str, str]:
        return {
            "DD-API-KEY": self.settings.DD_API_KEY,
            "DD-APPLICATION-KEY": self.settings.DD_APP_KEY,
            "Content-Type": "application/json",
        }

    async def get_or_create_case_project_id(self, *, name: str, key: str = "SEN") -> str | None:
        if not (self.settings.DD_API_KEY and self.settings.DD_APP_KEY):
            return None
        if name in self._case_project_cache:
            return self._case_project_cache[name]

        url = f"{self.settings.dd_api_base}/api/v2/cases/projects"

        async def _do() -> str | None:
            resp = await self._client.get(url, headers=self._auth_headers())
            resp.raise_for_status()
            projects = resp.json().get("data", []) or []
            for proj in projects:
                if (proj.get("attributes") or {}).get("name") == name and proj.get("id"):
                    pid = str(proj.get("id"))
                    self._case_project_cache[name] = pid
                    return pid

            payload = {"data": {"type": "project", "attributes": {"name": name, "key": key}}}
            resp2 = await self._client.post(url, headers=self._auth_headers(), content=json.dumps(payload))
            resp2.raise_for_status()
            pid = str((resp2.json().get("data") or {}).get("id") or "")
            if pid:
                self._case_project_cache[name] = pid
                return pid
            return None

        return await async_retry(_do, attempts=3, retry_on=(Exception,))

    async def find_dashboard_id_by_title(self, *, title: str) -> str | None:
        if self._dashboard_id_cache:
            return self._dashboard_id_cache
        if not (self.settings.DD_API_KEY and self.settings.DD_APP_KEY):
            return None
        url = f"{self.settings.dd_api_base}/api/v1/dashboard"

        async def _do() -> str | None:
            resp = await self._client.get(url, headers=self._auth_headers())
            resp.raise_for_status()
            for d in (resp.json().get("dashboards") or []):
                if d.get("title") == title and d.get("id"):
                    self._dashboard_id_cache = str(d.get("id"))
                    return self._dashboard_id_cache
            return None

        return await async_retry(_do, attempts=3, retry_on=(Exception,))

    async def create_case(self, *, project_id: str, title: str, body_markdown: str, tags: list[str]) -> dict[str, Any]:
        # Different Datadog orgs can be picky about JSON:API "type" fields, so we try a few variants.
        payload_variants = [
            {
                "data": {
                    "type": "cases",
                    "attributes": {
                        "title": title,
                        "description": body_markdown,
                        "priority": "P3",
                        "type": "STANDARD",
                        "tags": tags,
                    },
                    "relationships": {"project": {"data": {"type": "project", "id": project_id}}},
                }
            },
            {
                "data": {
                    "type": "case",
                    "attributes": {
                        "title": title,
                        "description": body_markdown,
                        "priority": "P3",
                        "type": "STANDARD",
                        "tags": tags,
                    },
                    "relationships": {"project": {"data": {"type": "project", "id": project_id}}},
                }
            },
            {
                "data": {
                    "type": "cases",
                    "attributes": {
                        "title": title,
                        "description": body_markdown,
                        "priority": "P3",
                        "type": "STANDARD",
                        "tags": tags,
                    },
                    "relationships": {"project": {"data": {"type": "projects", "id": project_id}}},
                }
            },
        ]

        async def _do() -> dict[str, Any]:
            if self._dd_config:
                try:
                    from datadog_api_client.v2.api.case_management_api import CaseManagementApi  # type: ignore
                    from datadog_api_client.v2.model.case_create import CaseCreate  # type: ignore
                    from datadog_api_client.v2.model.case_create_attributes import CaseCreateAttributes  # type: ignore
                    from datadog_api_client.v2.model.case_create_relationships import CaseCreateRelationships  # type: ignore
                    from datadog_api_client.v2.model.case_create_request import CaseCreateRequest  # type: ignore
                    from datadog_api_client.v2.model.case_priority import CasePriority  # type: ignore
                    from datadog_api_client.v2.model.case_type import CaseType  # type: ignore
                    from datadog_api_client.v2.model.project_relationship import ProjectRelationship  # type: ignore
                    from datadog_api_client.v2.model.project_relationship_data import ProjectRelationshipData  # type: ignore
                    from datadog_api_client.v2.model.project_resource_type import ProjectResourceType  # type: ignore

                    def _sync() -> dict[str, Any]:
                        with ApiClient(self._dd_config) as api_client:
                            api = CaseManagementApi(api_client)
                            body = CaseCreateRequest(
                                data=CaseCreate(
                                    type="cases",
                                    attributes=CaseCreateAttributes(
                                        title=title,
                                        description=body_markdown,
                                        priority=CasePriority.P3,
                                        type=CaseType.STANDARD,
                                    ),
                                    relationships=CaseCreateRelationships(
                                        project=ProjectRelationship(
                                            data=ProjectRelationshipData(id=project_id, type=ProjectResourceType.PROJECT)
                                        )
                                    ),
                                )
                            )
                            return api.create_case(body=body)  # type: ignore[return-value]

                    return await anyio.to_thread.run_sync(_sync)
                except Exception:
                    pass

            url = f"{self.settings.dd_api_base}/api/v2/cases"
            last_exc: Exception | None = None
            for payload in payload_variants:
                try:
                    resp = await self._client.post(url, headers=self._auth_headers(), content=json.dumps(payload))
                    resp.raise_for_status()
                    return resp.json()
                except Exception as e:
                    last_exc = e
                    continue
            assert last_exc is not None
            raise last_exc

        return await async_retry(_do, attempts=3, retry_on=(Exception,))

    async def create_incident(self, *, title: str, body_markdown: str, tags: list[str]) -> dict[str, Any]:
        payload = {"data": {"type": "incidents", "attributes": {"title": title, "customer_impact_scope": "minor"}}}

        async def _do() -> dict[str, Any]:
            if self._dd_config:
                try:
                    from datadog_api_client.v2.api.incidents_api import IncidentsApi  # type: ignore
                    from datadog_api_client.v2.model.incident_create_attributes import IncidentCreateAttributes  # type: ignore
                    from datadog_api_client.v2.model.incident_create_data import IncidentCreateData  # type: ignore
                    from datadog_api_client.v2.model.incident_create_request import IncidentCreateRequest  # type: ignore
                    from datadog_api_client.v2.model.incident_type import IncidentType  # type: ignore

                    def _sync() -> dict[str, Any]:
                        with ApiClient(self._dd_config) as api_client:
                            api = IncidentsApi(api_client)
                            body = IncidentCreateRequest(
                                data=IncidentCreateData(
                                    type=IncidentType.INCIDENTS,
                                    attributes=IncidentCreateAttributes(title=title, customer_impact_scope="minor", is_test=True),
                                )
                            )
                            return api.create_incident(body=body)  # type: ignore[return-value]

                    return await anyio.to_thread.run_sync(_sync)
                except Exception:
                    pass

            url = f"{self.settings.dd_api_base}/api/v2/incidents"
            resp = await self._client.post(url, headers=self._auth_headers(), content=json.dumps(payload))
            resp.raise_for_status()
            return resp.json()

        incident = await async_retry(_do, attempts=3, retry_on=(Exception,))

        # Best-effort: add a timeline entry (some orgs may not allow; ignore failures).
        try:
            inc_id = incident.get("data", {}).get("id")
            if inc_id:
                note_url = f"{self.settings.dd_api_base}/api/v2/incidents/{inc_id}/relationships/timeline"
                note_payload = {
                    "data": {
                        "type": "incident_timeline_cells",
                        "attributes": {"cell_type": "postmortem", "content": body_markdown},
                    }
                }
                resp = await self._client.post(note_url, headers=self._auth_headers(), content=json.dumps(note_payload))
                _ = resp.status_code
        except Exception:
            pass

        return incident
