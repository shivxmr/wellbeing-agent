from __future__ import annotations

import json


def strip_code_fences(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if len(lines) >= 3 and lines[0].startswith("```") and lines[-1].startswith("```"):
            return "\n".join(lines[1:-1]).strip()
    return s


def extract_json_object(text: str) -> str:
    s = strip_code_fences(text)
    first = s.find("{")
    last = s.rfind("}")
    if first == -1 or last == -1 or last <= first:
        raise ValueError("No JSON object found")
    return s[first : last + 1]


def parse_json_object(text: str) -> dict:
    s = strip_code_fences(text)
    try:
        data = json.loads(s)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass

    extracted = extract_json_object(s)
    data = json.loads(extracted)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    return data

