from __future__ import annotations

from app.content_store import ContentStore


def test_retrieval_prefers_matching_tags():
    store = ContentStore.load("wellbeing_content.json")
    items = store.retrieve(query_terms=["stress"], k=2)
    assert items
    assert items[0].id in {"ritual-breathing", "micro-movements", "gratitude-journal"}
    assert any("stress" in t for t in items[0].tags) or any("stress" in t for item in items for t in item.tags)


def test_retrieve_scored_reports_match():
    store = ContentStore.load("wellbeing_content.json")
    items, score = store.retrieve_scored(query_terms=["screen", "bed"], k=1)
    assert items
    assert score >= 1


def test_retrieval_handles_lonely_synonym():
    store = ContentStore.load("wellbeing_content.json")
    items, score = store.retrieve_scored(query_terms=["lonely"], k=1)
    assert items
    assert items[0].id == "connection-prompt"
    assert score >= 1


def test_retrieval_handles_phone_as_devices():
    store = ContentStore.load("wellbeing_content.json")
    items, score = store.retrieve_scored(query_terms=["phone"], k=1)
    assert items
    assert items[0].id == "digital-detox"
    assert score >= 1
