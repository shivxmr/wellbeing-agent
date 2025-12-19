from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient

from app.content_store import ContentStore
from app.main import app, get_event_repository, get_workflow
from app.repository import WellbeingEvent, WellbeingEventRepository
from app.workflow import WellbeingWorkflow


class FailingLLM:
    async def generate_text(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        raise RuntimeError("LLM unavailable")

    async def generate_json(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        schema: dict[str, Any] | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> dict[str, Any]:
        raise RuntimeError("LLM unavailable")


@dataclass
class FakeRepo(WellbeingEventRepository):
    async def insert_event(self, event: WellbeingEvent) -> None:
        return None


def test_no_exercise_constraint_avoids_exercise_content():
    repo = FakeRepo()
    workflow = WellbeingWorkflow(llm=FailingLLM(), content_store=ContentStore.load("wellbeing_content.json"))

    app.dependency_overrides[get_event_repository] = lambda: repo
    app.dependency_overrides[get_workflow] = lambda: workflow
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/v1/wellbeing/respond",
                json={
                    "messages": [{"role": "user", "content": "I need exercise"}],
                    "preferences": {"constraints": ["no exercise"]},
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["plan"] is not None
            action = body["plan"]["actions"][0]
            assert action["source_content_id"] != "nature-walk"
            assert action["title"] != "10-Minute Outdoor Reset"
    finally:
        app.dependency_overrides.clear()

