from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class Role(str, Enum):
    user = "user"
    assistant = "assistant"
    system = "system"


class ChatMessage(BaseModel):
    role: Role
    content: str = Field(min_length=1, max_length=10_000)


class Preferences(BaseModel):
    time_budget_min: int | None = Field(default=None, ge=1, le=240)
    focus_tags: list[str] | None = None
    constraints: list[str] | None = None


class WellbeingRequest(BaseModel):
    session_id: UUID | None = None
    messages: list[ChatMessage] = Field(min_length=1, max_length=50)
    preferences: Preferences | None = None
    metadata: dict[str, Any] | None = None


class Action(BaseModel):
    id: str
    title: str
    duration_min: int = Field(ge=1, le=240)
    when: str
    steps: list[str] = Field(min_length=1, max_length=10)
    why_this_helps: str
    safety_notes: str | None = None
    source_content_id: str | None = None


class Plan(BaseModel):
    actions: list[Action] = Field(min_length=1, max_length=2)


class Sentiment(BaseModel):
    label: str
    score: float = Field(ge=-1.0, le=1.0)


class Reflection(BaseModel):
    sentiment: Sentiment
    themes: list[str] = Field(min_length=0, max_length=10)


class Safety(BaseModel):
    is_crisis: bool = False
    matched_terms: list[str] = Field(default_factory=list)


class WellbeingResponse(BaseModel):
    session_id: UUID
    run_id: UUID
    reply: str
    plan: Plan | None = None
    reflection: Reflection
    content_refs: list[str] = Field(default_factory=list)
    safety: Safety = Field(default_factory=Safety)
