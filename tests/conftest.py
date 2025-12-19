from __future__ import annotations

import sys
from dataclasses import dataclass, field
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("SUPABASE_URL", "http://localhost")
os.environ.setdefault("SUPABASE_SERVICE_KEY", "test")

from app.content_store import ContentStore
from app.llm import MockLLMClient
from app.main import app, get_event_repository, get_workflow
from app.repository import WellbeingEvent, WellbeingEventRepository
from app.workflow import WellbeingWorkflow


@dataclass
class FakeRepo(WellbeingEventRepository):
    events: list[WellbeingEvent] = field(default_factory=list)

    async def insert_event(self, event: WellbeingEvent) -> None:
        self.events.append(event)


@pytest.fixture
def client_and_repo():
    repo = FakeRepo()
    workflow = WellbeingWorkflow(
        llm=MockLLMClient(
            json_by_purpose={
                "reflection": [{"themes": ["stress", "sleep"]}],
                "plan": [
                    {
                        "actions": [
                            {
                                "id": "action-1",
                                "title": "5-minute breathing reset",
                                "duration_min": 5,
                                "when": "midday or after a stressful moment",
                                "steps": [
                                    "Find a comfortable seat.",
                                    "Inhale for 4 counts, hold for 4, exhale for 6.",
                                    "Repeat for five cycles.",
                                ],
                                "why_this_helps": "Slow exhalations can help lower acute stress and reset your attention.",
                                "safety_notes": "Stop if you feel lightheaded and breathe normally.",
                                "source_content_id": "ritual-breathing",
                            }
                        ]
                    }
                ],
            },
            text_by_purpose={
                "reply": [
                    "That sounds really tough. If you're up for it, let's try one small reset today. Would you like to do the 5-minute breathing reset now or later?"
                ]
            },
        ),
        content_store=ContentStore.load("wellbeing_content.json"),
    )
    app.dependency_overrides[get_event_repository] = lambda: repo
    app.dependency_overrides[get_workflow] = lambda: workflow
    with TestClient(app) as client:
        yield client, repo
    app.dependency_overrides.clear()
