from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WellbeingEvent:
    session_id: UUID
    run_id: UUID | None
    request_id: str | None
    event_type: str
    step_name: str | None = None
    status: str | None = None
    payload: dict[str, Any] | None = None


class WellbeingEventRepository:
    async def insert_event(self, event: WellbeingEvent) -> None:
        raise NotImplementedError


class SupabaseWellbeingEventRepository(WellbeingEventRepository):
    def __init__(
        self,
        *,
        http: httpx.AsyncClient,
        supabase_url: str,
        supabase_service_key: str,
        table_name: str = "wellbeing-agent",
    ) -> None:
        self._http = http
        self._endpoint = f"{supabase_url.rstrip('/')}/rest/v1/{table_name}"
        self._headers = {
            "apikey": supabase_service_key,
            "authorization": f"Bearer {supabase_service_key}",
            "content-type": "application/json",
            "prefer": "return=minimal",
        }

    async def insert_event(self, event: WellbeingEvent) -> None:
        row: dict[str, Any] = {
            "session_id": str(event.session_id),
            "run_id": str(event.run_id) if event.run_id else None,
            "request_id": event.request_id,
            "event_type": event.event_type,
            "step_name": event.step_name,
            "status": event.status,
            "payload": event.payload or {},
        }

        resp = await self._http.post(self._endpoint, headers=self._headers, json=row)
        if resp.status_code >= 400:
            logger.error(
                "supabase_insert_failed",
                extra={
                    "fields": {
                        "status_code": resp.status_code,
                        "response_text": resp.text[:2_000],
                        "endpoint": self._endpoint,
                    }
                },
            )
            raise RuntimeError(f"Supabase insert failed: {resp.status_code}")
