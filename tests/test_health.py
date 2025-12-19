from __future__ import annotations


def test_healthz(client_and_repo):
    client, _ = client_and_repo
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}

