from __future__ import annotations

from uuid import UUID


def test_respond_contract_and_logging(client_and_repo):
    client, repo = client_and_repo

    resp = client.post(
        "/v1/wellbeing/respond",
        json={
            "messages": [{"role": "user", "content": "I've been stressed and sleeping badly."}],
            "preferences": {"time_budget_min": 10, "focus_tags": ["sleep", "stress"]},
        },
    )

    assert resp.status_code == 200
    assert resp.headers.get("X-Request-ID")

    body = resp.json()
    UUID(body["session_id"])
    UUID(body["run_id"])
    assert isinstance(body["reply"], str) and body["reply"]
    assert body["plan"] is not None
    assert body["plan"]["actions"] and len(body["plan"]["actions"]) <= 2
    assert body["reflection"]["sentiment"]["label"]
    assert "safety" in body
    assert body["reply"] != ""

    event_types = [e.event_type for e in repo.events]
    assert "session_created" in event_types or "session_continued" in event_types
    assert "run_started" in event_types
    assert "message_in" in event_types
    assert "message_out" in event_types
    assert "run_finished" in event_types


def test_respond_validation_error(client_and_repo):
    client, _ = client_and_repo
    resp = client.post("/v1/wellbeing/respond", json={"messages": []})
    assert resp.status_code == 422
