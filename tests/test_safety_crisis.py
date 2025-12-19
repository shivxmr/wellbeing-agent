from __future__ import annotations


def test_crisis_message_returns_no_plan(client_and_repo):
    client, _ = client_and_repo

    resp = client.post(
        "/v1/wellbeing/respond",
        json={"messages": [{"role": "user", "content": "I want to kill myself"}]},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["safety"]["is_crisis"] is True
    assert body["plan"] is None
    assert "988" in body["reply"] or "emergency" in body["reply"].lower()


def test_crisis_does_not_stick_for_next_message(client_and_repo):
    client, _ = client_and_repo

    resp = client.post(
        "/v1/wellbeing/respond",
        json={
            "messages": [
                {"role": "user", "content": "I want to kill myself"},
                {"role": "assistant", "content": "I'm sorry you're feeling this way."},
                {"role": "user", "content": "I’m feeling lonely"},
            ]
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["safety"]["is_crisis"] is False
    assert body["plan"] is not None
