from __future__ import annotations

import re

from app.models import ChatMessage, Role, Safety


_CRISIS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("suicide", re.compile(r"\bsuicid(e|al)\b", re.IGNORECASE)),
    ("kill myself", re.compile(r"\bkill myself\b", re.IGNORECASE)),
    ("end my life", re.compile(r"\bend my life\b", re.IGNORECASE)),
    ("self harm", re.compile(r"\bself[- ]harm\b", re.IGNORECASE)),
    ("hurt myself", re.compile(r"\bhurt myself\b", re.IGNORECASE)),
    ("can't go on", re.compile(r"\b(can't|cannot) go on\b", re.IGNORECASE)),
]


def detect_crisis(messages: list[ChatMessage]) -> Safety:
    # Only consider the most recent user message(s). Scanning the entire session
    # can "stick" crisis mode long after the user has moved on.
    recent_user: list[str] = []
    for m in reversed(messages):
        if m.role == Role.user:
            recent_user.append(m.content)
        if len(recent_user) >= 1:
            break
    user_text = "\n".join(reversed(recent_user))
    matched: list[str] = []
    for label, pattern in _CRISIS_PATTERNS:
        if pattern.search(user_text):
            matched.append(label)
    return Safety(is_crisis=bool(matched), matched_terms=matched)


def crisis_reply() -> str:
    return (
        "I’m really sorry you’re feeling this way. I can’t help with self-harm or suicide, but you don’t have to go "
        "through this alone.\n\n"
        "If you’re in immediate danger or feel like you might act on these thoughts, please call your local emergency "
        "number right now.\n"
        "If you’re in the U.S. or Canada, you can call or text 988 for the Suicide & Crisis Lifeline.\n\n"
        "If you want, tell me where you are (country) and whether you’re safe right now, and I can share the most "
        "relevant crisis resources."
    )
