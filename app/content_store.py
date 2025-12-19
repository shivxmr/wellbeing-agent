from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field


class WellbeingContentItem(BaseModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    body: str = Field(min_length=1)


def _tokenize(text: str) -> set[str]:
    # Split on underscores too so tags like "lower_back" can match "lower back".
    parts = re.split(r"[^a-z0-9]+", text.lower())
    return {p for p in parts if p}


_QUERY_SYNONYMS: dict[str, set[str]] = {
    "happy": {"joy", "mood", "gratitude", "grateful"},
    "joy": {"happy", "mood"},
    "mood": {"happy", "joy"},
    "lonely": {"loneliness", "alone", "isolated", "social", "connection"},
    "loneliness": {"lonely", "alone", "isolated", "social", "connection"},
    "alone": {"lonely", "loneliness", "isolated"},
    "phone": {"phones", "screen", "screens", "device", "devices", "digital"},
    "phones": {"phone", "screen", "screens", "device", "devices", "digital"},
    "screen": {"screens", "phone", "device", "devices", "digital"},
    "screens": {"screen", "phone", "device", "devices", "digital"},
    "device": {"devices", "phone", "screen", "digital"},
    "devices": {"device", "phone", "screen", "digital"},
    "breakup": {"relationship", "relationships"},
    "relationship": {"relationships", "social", "connection"},
    "relationships": {"relationship", "social", "connection"},
}


def _expand_query_tokens(tokens: set[str]) -> set[str]:
    expanded = set(tokens)
    for token in list(tokens):
        expanded |= _QUERY_SYNONYMS.get(token, set())
    return expanded


def _stable_int_seed(seed: str) -> int:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=False)


def _sample_items(items: tuple[WellbeingContentItem, ...], *, seed: str, k: int) -> list[WellbeingContentItem]:
    if not items:
        return []
    n = len(items)
    k = max(1, min(k, n))
    start = _stable_int_seed(seed) % n
    selected: list[WellbeingContentItem] = []
    seen: set[str] = set()
    for offset in range(n):
        item = items[(start + offset) % n]
        if item.id in seen:
            continue
        selected.append(item)
        seen.add(item.id)
        if len(selected) >= k:
            break
    return selected


@dataclass(frozen=True)
class ContentStore:
    items: tuple[WellbeingContentItem, ...]

    @classmethod
    def load(cls, path: str) -> "ContentStore":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        items = tuple(WellbeingContentItem.model_validate(x) for x in raw)
        return cls(items=items)

    def retrieve_scored(self, *, query_terms: list[str], k: int = 3) -> tuple[list[WellbeingContentItem], int]:
        query_tokens: set[str] = set()
        for t in query_terms:
            query_tokens |= _tokenize(t)

        if not query_tokens:
            return _sample_items(self.items, seed="default", k=k), 0

        query_tokens = _expand_query_tokens(query_tokens)

        scored: list[tuple[int, WellbeingContentItem]] = []
        for item in self.items:
            haystack = " ".join([item.title, item.summary, item.body, " ".join(item.tags)])
            item_tokens = _tokenize(haystack)
            score = len(query_tokens & item_tokens)
            scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        max_score = scored[0][0] if scored else 0
        if max_score <= 0:
            seed = "|".join(sorted(query_tokens))
            return _sample_items(self.items, seed=seed, k=k), 0

        selected: list[WellbeingContentItem] = []
        seen_ids: set[str] = set()

        for score, item in scored:
            if score <= 0:
                continue
            if item.id in seen_ids:
                continue
            selected.append(item)
            seen_ids.add(item.id)
            if len(selected) >= k:
                break

        if len(selected) < k:
            for _, item in scored:
                if item.id in seen_ids:
                    continue
                selected.append(item)
                seen_ids.add(item.id)
                if len(selected) >= k:
                    break

        return selected, int(max_score)

    def retrieve(self, *, query_terms: list[str], k: int = 3) -> list[WellbeingContentItem]:
        items, _ = self.retrieve_scored(query_terms=query_terms, k=k)
        return items
