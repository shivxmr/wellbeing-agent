from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from typing_extensions import TypedDict

from app.content_store import ContentStore, WellbeingContentItem
from app.llm import LLMClient
from app.models import (
    Action,
    Plan,
    Preferences,
    Reflection,
    Role,
    Sentiment,
    WellbeingRequest,
    WellbeingResponse,
)
from app.repository import WellbeingEvent, WellbeingEventRepository
from app.safety import crisis_reply, detect_crisis

logger = logging.getLogger(__name__)


def _truncate(text: str, limit: int = 2_000) -> str:
    s = str(text)
    return s if len(s) <= limit else s[:limit] + "…"


class _State(TypedDict, total=False):
    session_id: UUID
    run_id: UUID
    request_id: str
    request: WellbeingRequest
    repo: WellbeingEventRepository

    safety_is_crisis: bool
    safety_matched_terms: list[str]

    reflection: Reflection
    content_items: list[WellbeingContentItem]
    plan: Plan | None
    reply: str


def _last_user_text(messages: list[dict[str, Any]] | list[Any]) -> str:
    for msg in reversed(messages):
        try:
            if getattr(msg, "role", None) == Role.user:
                return str(getattr(msg, "content", ""))
        except Exception:
            continue
    return ""

def _extract_keywords(text: str, limit: int = 8) -> list[str]:
    stop = {
        "i",
        "im",
        "i'm",
        "me",
        "my",
        "mine",
        "you",
        "your",
        "yours",
        "we",
        "our",
        "ours",
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "to",
        "of",
        "in",
        "on",
        "for",
        "with",
        "at",
        "from",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "it",
        "this",
        "that",
        "today",
        "really",
        "just",
        "very",
        "feel",
        "feeling",
        "like",
        "want",
        "need",
    }
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    keywords: list[str] = []
    for t in tokens:
        if len(t) < 4:
            continue
        if t in stop:
            continue
        if t not in keywords:
            keywords.append(t)
        if len(keywords) >= limit:
            break
    return keywords


_NEGATIVE_CONSTRAINT_PREFIXES = ("no ", "avoid ", "don't ", "do not ", "not ")


def _is_negative_constraint(text: str) -> bool:
    normalized = text.strip().lower()
    return any(normalized.startswith(prefix) for prefix in _NEGATIVE_CONSTRAINT_PREFIXES)


def _constraints_disallow_exercise(constraints: list[str] | None) -> bool:
    if not constraints:
        return False
    for constraint in constraints:
        normalized = constraint.strip().lower()
        if re.search(r"\b(no|avoid|don't|do not|not)\b.*\b(exercise|workout)\b", normalized):
            return True
    return False


def _is_exercise_content(item: WellbeingContentItem) -> bool:
    return any(tag.lower() == "exercise" for tag in item.tags)


def _heuristic_sentiment(text: str) -> Sentiment:
    pos_words = {"calm", "okay", "good", "better", "grateful", "hopeful", "relieved", "happy", "joy", "joyful"}
    neg_words = {
        "stress",
        "stressed",
        "anxious",
        "sad",
        "down",
        "tired",
        "overwhelmed",
        "burnt",
        "burned",
        "lonely",
        "loneliness",
        "depressed",
        "hopeless",
    }
    tokens = re.findall(r"[a-z']+", text.lower())
    pos = sum(1 for t in tokens if t in pos_words)
    neg = sum(1 for t in tokens if t in neg_words)
    denom = max(pos + neg, 1)
    score = (pos - neg) / denom
    if score > 0.25:
        label = "positive"
    elif score < -0.25:
        label = "negative"
    else:
        label = "neutral"
    return Sentiment(label=label, score=float(max(min(score, 1.0), -1.0)))


def _fallback_reply(last_user: str, reflection: Reflection, plan: Plan) -> str:
    feeling = ""
    if reflection.sentiment.label == "negative":
        feeling = "I’m sorry you’re feeling this way."
    elif reflection.sentiment.label == "positive":
        feeling = "I’m glad to hear that."
    else:
        feeling = "Thanks for sharing that."

    action = plan.actions[0]
    theme_hint = ""
    if reflection.themes:
        theme_hint = f" It sounds like {reflection.themes[0].lower()} has been coming up for you."

    user_hint = ""
    kw = _extract_keywords(last_user, limit=2)
    if kw:
        user_hint = f" I’m hearing “{kw[0]}”{f' and “{kw[1]}”' if len(kw) > 1 else ''}."

    return (
        f"{feeling}{user_hint}{theme_hint} If you’re up for it, here’s one small step for today: "
        f"“{action.title}” ({action.duration_min} min). "
        f"Would you prefer to do it {action.when}, or pick a different time that fits your day?"
    )


def _plan_schema() -> dict[str, Any]:
    return Plan.model_json_schema()


def _themes_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "themes": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
        },
        "required": ["themes"],
        "additionalProperties": False,
    }


def _fallback_plan(preferences: Preferences | None, content_items: list[WellbeingContentItem]) -> Plan:
    duration = 5
    if preferences and preferences.time_budget_min:
        duration = max(1, min(preferences.time_budget_min, 10))

    content_id = content_items[0].id if content_items else None
    steps: list[str] = []
    if content_items:
        steps = [s.strip() for s in re.split(r"[.\n]+", content_items[0].body) if s.strip()][:5]
    if not steps:
        steps = ["Take 5 slow breaths, exhaling longer than you inhale.", "Notice one thing you can do next."]

    action = Action(
        id="action-1",
        title=content_items[0].title if content_items else "5-minute reset",
        duration_min=duration,
        when="today, at a calm moment",
        steps=steps,
        why_this_helps="Small, low-effort actions can reduce stress and build momentum.",
        safety_notes="Stop if anything feels uncomfortable; adjust as needed.",
        source_content_id=content_id,
    )
    return Plan(actions=[action])


@dataclass
class WellbeingWorkflow:
    llm: LLMClient
    content_store: ContentStore
    _graph: Any = None

    def _build_graph(self):
        builder = StateGraph(_State)
        builder.add_node("safety_check", self._safety_check)
        builder.add_node("reflect", self._reflect)
        builder.add_node("retrieve_content", self._retrieve_content)
        builder.add_node("plan", self._plan)
        builder.add_node("reply", self._reply)
        builder.add_node("validate", self._validate)
        builder.add_node("crisis", self._crisis)

        builder.add_edge(START, "safety_check")
        builder.add_conditional_edges(
            "safety_check",
            self._route_after_safety,
            {"crisis": "crisis", "ok": "reflect"},
        )
        builder.add_edge("crisis", END)
        builder.add_edge("reflect", "retrieve_content")
        builder.add_edge("retrieve_content", "plan")
        builder.add_edge("plan", "reply")
        builder.add_edge("reply", "validate")
        builder.add_edge("validate", END)
        return builder.compile()

    def __post_init__(self) -> None:
        self._graph = self._build_graph()

    async def run(
        self,
        *,
        session_id: UUID,
        run_id: UUID,
        request_id: str,
        request: WellbeingRequest,
        repo: WellbeingEventRepository,
    ) -> WellbeingResponse:
        graph = self._graph
        state: _State = {
            "session_id": session_id,
            "run_id": run_id,
            "request_id": request_id,
            "request": request,
            "repo": repo,
        }

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=None,
                request_id=request_id,
                event_type="session_created" if request.session_id is None else "session_continued",
                status="ok",
            ),
        )

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="run_started",
                status="started",
                payload={
                    "message_count": len(request.messages),
                    "llm_client": type(self.llm).__name__,
                    "llm_model": getattr(self.llm, "model", None),
                },
            ),
        )

        for msg in request.messages:
            await self._safe_event(
                repo,
                WellbeingEvent(
                    session_id=session_id,
                    run_id=run_id,
                    request_id=request_id,
                    event_type="message_in",
                    payload={"role": msg.role.value, "content": msg.content},
                ),
            )

        try:
            out = await graph.ainvoke(state)
            reply = out.get("reply") or ""
            plan = out.get("plan")
            reflection = out.get("reflection") or Reflection(sentiment=_heuristic_sentiment(""), themes=[])
            safety_terms = out.get("safety_matched_terms") or []
            is_crisis = bool(out.get("safety_is_crisis"))

            content_items = out.get("content_items") or []
            content_refs = sorted(
                {a.source_content_id for a in (plan.actions if plan else []) if a.source_content_id}  # type: ignore[union-attr]
            )
            if not content_refs and content_items:
                content_refs = [c.id for c in content_items]

            await self._safe_event(
                repo,
                WellbeingEvent(
                    session_id=session_id,
                    run_id=run_id,
                    request_id=request_id,
                    event_type="message_out",
                    payload={"content": reply},
                ),
            )
            await self._safe_event(
                repo,
                WellbeingEvent(
                    session_id=session_id,
                    run_id=run_id,
                    request_id=request_id,
                    event_type="run_finished",
                    status="ok",
                ),
            )

            return WellbeingResponse(
                session_id=session_id,
                run_id=run_id,
                reply=reply,
                plan=plan,
                reflection=reflection,
                content_refs=content_refs,
                safety={"is_crisis": is_crisis, "matched_terms": safety_terms},
            )
        except Exception as exc:
            await self._safe_event(
                repo,
                WellbeingEvent(
                    session_id=session_id,
                    run_id=run_id,
                    request_id=request_id,
                    event_type="run_finished",
                    status="failed",
                    payload={"error_type": exc.__class__.__name__, "error": str(exc)},
                ),
            )
            raise

    async def _safe_event(self, repo: WellbeingEventRepository, event: WellbeingEvent) -> None:
        try:
            await repo.insert_event(event)
        except Exception:
            logger.exception(
                "db_log_failed",
                extra={
                    "fields": {
                        "event_type": event.event_type,
                        "step_name": event.step_name,
                        "status": event.status,
                    }
                },
            )

    def _route_after_safety(self, state: _State) -> str:
        return "crisis" if state.get("safety_is_crisis") else "ok"

    async def _safety_check(self, state: _State) -> dict[str, Any]:
        repo = state["repo"]
        session_id = state["session_id"]
        run_id = state["run_id"]
        request_id = state["request_id"]

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_started",
                step_name="safety_check",
                status="started",
            ),
        )

        safety = detect_crisis(state["request"].messages)
        payload = {"is_crisis": safety.is_crisis, "matched_terms": safety.matched_terms}
        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_finished",
                step_name="safety_check",
                status="ok",
                payload=payload,
            ),
        )

        return {"safety_is_crisis": safety.is_crisis, "safety_matched_terms": safety.matched_terms}

    async def _crisis(self, state: _State) -> dict[str, Any]:
        repo = state["repo"]
        session_id = state["session_id"]
        run_id = state["run_id"]
        request_id = state["request_id"]

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_started",
                step_name="crisis",
                status="started",
            ),
        )
        reply = crisis_reply()
        reflection = Reflection(sentiment=Sentiment(label="negative", score=-1.0), themes=["crisis"])
        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_finished",
                step_name="crisis",
                status="ok",
            ),
        )
        return {"reply": reply, "plan": None, "reflection": reflection, "content_items": []}

    async def _reflect(self, state: _State) -> dict[str, Any]:
        repo = state["repo"]
        session_id = state["session_id"]
        run_id = state["run_id"]
        request_id = state["request_id"]

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_started",
                step_name="reflect",
                status="started",
            ),
        )

        messages = state["request"].messages
        last_user = _last_user_text(messages)
        sentiment = _heuristic_sentiment(last_user)

        sys = "You are an assistant that extracts concise wellbeing themes from a user's messages."
        user = (
            "Extract 2-6 short themes (nouns/phrases) that summarize what the user is experiencing.\n\n"
            f"User message:\n{last_user}\n"
        )
        themes: list[str] = []
        reflect_status = "ok"
        reflect_payload: dict[str, Any] = {}
        try:
            data = await self.llm.generate_json(purpose="reflection", system=sys, user=user, schema=_themes_schema())
            themes = [str(t).strip() for t in (data.get("themes") or []) if str(t).strip()][:6]
        except Exception as exc:
            reflect_status = "degraded"
            reflect_payload = {"llm_error_type": exc.__class__.__name__, "llm_error": _truncate(exc)}
        reflection = Reflection(sentiment=sentiment, themes=themes)

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_finished",
                step_name="reflect",
                status=reflect_status,
                payload={
                    "sentiment": reflection.sentiment.model_dump(),
                    "themes": reflection.themes,
                    **reflect_payload,
                },
            ),
        )
        return {"reflection": reflection}

    async def _retrieve_content(self, state: _State) -> dict[str, Any]:
        repo = state["repo"]
        session_id = state["session_id"]
        run_id = state["run_id"]
        request_id = state["request_id"]

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_started",
                step_name="retrieve_content",
                status="started",
            ),
        )

        request = state["request"]
        reflection = state.get("reflection")
        last_user = _last_user_text(request.messages)

        # Two-stage retrieval: prioritize what the user actually typed (plus themes/constraints),
        # and only fall back to focus tags if there's no match at all.
        primary_terms: list[str] = []
        if reflection:
            primary_terms.extend(reflection.themes)
        primary_terms.extend(_extract_keywords(last_user, limit=8))
        constraints = request.preferences.constraints if request.preferences and request.preferences.constraints else []
        if constraints:
            # Constraints often include prohibitions like "no intense exercise" which should
            # not bias retrieval toward the prohibited term.
            primary_terms.extend([c for c in constraints if not _is_negative_constraint(c)])

        items, max_score = self.content_store.retrieve_scored(query_terms=primary_terms, k=3)
        query_terms = list(primary_terms)
        if max_score <= 0 and request.preferences and request.preferences.focus_tags:
            query_terms.extend(request.preferences.focus_tags)
            items = self.content_store.retrieve(query_terms=query_terms, k=3)

        if _constraints_disallow_exercise(constraints):
            items = sorted(items, key=lambda item: 1 if _is_exercise_content(item) else 0)
        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_finished",
                step_name="retrieve_content",
                status="ok",
                payload={
                    "query_terms": query_terms,
                    "content_ids": [i.id for i in items],
                    "max_score": max_score,
                    "disallow_exercise": _constraints_disallow_exercise(constraints),
                },
            ),
        )
        return {"content_items": items}

    async def _plan(self, state: _State) -> dict[str, Any]:
        repo = state["repo"]
        session_id = state["session_id"]
        run_id = state["run_id"]
        request_id = state["request_id"]

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_started",
                step_name="plan",
                status="started",
            ),
        )

        request = state["request"]
        reflection = state.get("reflection") or Reflection(sentiment=_heuristic_sentiment(""), themes=[])
        content_items = state.get("content_items") or []
        content_ids = [c.id for c in content_items]

        prefs = request.preferences.model_dump() if request.preferences else None
        content_blob = "\n\n".join(
            f"- id: {c.id}\n  title: {c.title}\n  summary: {c.summary}\n  tags: {c.tags}\n  body: {c.body}"
            for c in content_items
        )

        sys = (
            "You are a wellbeing coaching assistant. Create a tiny, safe, achievable plan for the next day.\n"
            "Constraints:\n"
            "- Output ONLY JSON (no markdown).\n"
            "- 1-2 actions maximum.\n"
            "- Each action must be time-bounded, low-risk, and realistic.\n"
            "- Do not give medical advice or claims.\n"
            "- Respect user constraints.\n"
            f"- Prefer grounding actions in the provided content ids: {content_ids}\n"
        )
        user = (
            f"User messages (most recent last):\n{[m.model_dump() for m in request.messages]}\n\n"
            f"Preferences:\n{prefs}\n\n"
            f"Reflection:\n{reflection.model_dump()}\n\n"
            f"Curated content:\n{content_blob}\n\n"
            "Return a JSON object matching the Plan schema. Include `source_content_id` when applicable."
        )

        plan_status = "ok"
        plan_payload: dict[str, Any] = {}
        try:
            data = await self.llm.generate_json(
                purpose="plan",
                system=sys,
                user=user,
                schema=_plan_schema(),
                temperature=0.0,
                max_output_tokens=800,
            )
            try:
                plan = Plan.model_validate(data)
            except ValidationError as exc:
                plan_status = "degraded"
                plan_payload = {"plan_validation_error": str(exc)}
                plan = _fallback_plan(request.preferences, content_items)
        except Exception as exc:
            plan_status = "degraded"
            plan_payload = {"llm_error_type": exc.__class__.__name__, "llm_error": _truncate(exc)}
            plan = _fallback_plan(request.preferences, content_items)

        plan = self._enforce_plan_constraints(plan, request.preferences, content_ids)

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_finished",
                step_name="plan",
                status=plan_status,
                payload={"plan": plan.model_dump(), **plan_payload},
            ),
        )
        return {"plan": plan}

    async def _reply(self, state: _State) -> dict[str, Any]:
        repo = state["repo"]
        session_id = state["session_id"]
        run_id = state["run_id"]
        request_id = state["request_id"]

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_started",
                step_name="reply",
                status="started",
            ),
        )

        request = state["request"]
        plan = state.get("plan") or _fallback_plan(request.preferences, state.get("content_items") or [])
        reflection = state.get("reflection") or Reflection(sentiment=_heuristic_sentiment(""), themes=[])
        last_user = _last_user_text(request.messages)

        sys = (
            "You are an empathetic wellbeing assistant.\n"
            "Write a short, warm response that:\n"
            "- Acknowledges the user's feelings.\n"
            "- Suggests the plan actions without sounding prescriptive.\n"
            "- Includes a single gentle follow-up question.\n"
            "- Avoids medical claims.\n"
        )
        user = (
            f"User message:\n{last_user}\n\n"
            f"Reflection:\n{reflection.model_dump()}\n\n"
            f"Plan:\n{plan.model_dump()}\n"
        )
        reply_status = "ok"
        reply_payload: dict[str, Any] = {}
        try:
            reply = await self.llm.generate_text(
                purpose="reply",
                system=sys,
                user=user,
                temperature=0.4,
                max_output_tokens=300,
            )
            reply = reply.strip()
        except Exception as exc:
            reply_status = "degraded"
            reply_payload = {"llm_error_type": exc.__class__.__name__, "llm_error": _truncate(exc)}
            reply = ""

        if not reply:
            reply = _fallback_reply(last_user=last_user, reflection=reflection, plan=plan)

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_finished",
                step_name="reply",
                status=reply_status,
                payload=reply_payload,
            ),
        )
        return {"reply": reply, "plan": plan}

    async def _validate(self, state: _State) -> dict[str, Any]:
        repo = state["repo"]
        session_id = state["session_id"]
        run_id = state["run_id"]
        request_id = state["request_id"]

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_started",
                step_name="validate",
                status="started",
            ),
        )

        request = state["request"]
        plan = state.get("plan")
        reply = (state.get("reply") or "").strip()
        content_items = state.get("content_items") or []
        content_ids = [c.id for c in content_items]

        if not plan:
            plan = _fallback_plan(request.preferences, content_items)
        plan = self._enforce_plan_constraints(plan, request.preferences, content_ids)

        if not reply:
            reply = "Thanks for sharing. Would you like a small plan for today, or something more reflective for tonight?"

        await self._safe_event(
            repo,
            WellbeingEvent(
                session_id=session_id,
                run_id=run_id,
                request_id=request_id,
                event_type="step_finished",
                step_name="validate",
                status="ok",
            ),
        )
        return {"plan": plan, "reply": reply}

    def _enforce_plan_constraints(self, plan: Plan, preferences: Preferences | None, allowed_content_ids: list[str]) -> Plan:
        max_duration = preferences.time_budget_min if preferences and preferences.time_budget_min else None
        actions: list[Action] = []
        for action in plan.actions[:2]:
            duration = action.duration_min
            if max_duration is not None:
                duration = min(duration, max_duration)
                duration = max(duration, 1)
            source_id = action.source_content_id
            if allowed_content_ids and (not source_id or source_id not in allowed_content_ids):
                source_id = allowed_content_ids[0]
            actions.append(
                action.model_copy(
                    update={
                        "duration_min": duration,
                        "source_content_id": source_id,
                    }
                )
            )
        return Plan(actions=actions)
