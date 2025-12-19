from __future__ import annotations

import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app


def main() -> None:
    with TestClient(app) as client:
        resp = client.post(
            "/v1/wellbeing/respond",
            json={
                "messages": [
                    {"role": "user", "content": "I feel a bit overwhelmed today and could use something small to reset."}
                ],
                "preferences": {"time_budget_min": 5, "focus_tags": ["stress"]},
            },
        )

        print("status_code:", resp.status_code)
        print("x_request_id:", resp.headers.get("X-Request-ID"))
        print(json.dumps(resp.json(), indent=2))


if __name__ == "__main__":
    main()
