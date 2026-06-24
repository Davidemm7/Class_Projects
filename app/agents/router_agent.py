"""Layer 5: intent router + lightweight language detection."""
from __future__ import annotations

import re

from app.agents.state import AgentState
from app.config import get_settings

_PL_HINTS = re.compile(r"[ąćęłńóśźż]|\b(ile|urlop|dni|przełożony|jak|czy|polityka)\b", re.IGNORECASE)
_RECORD_HINTS = re.compile(
    r"\b(my|how many|remaining|left|balance|taken|manager|saldo|ile|wykorzyst|przełożony)\b",
    re.IGNORECASE,
)
_RECORD_NOUNS = re.compile(r"\b(leave|holiday|vacation|urlop|days off|manager|przełożony)\b", re.IGNORECASE)


def detect_locale(text: str) -> str:
    return "pl" if _PL_HINTS.search(text) else "en"


def route(state: AgentState) -> AgentState:
    settings = get_settings()
    q = state.question
    state.locale = detect_locale(q)
    low = q.lower()
    if any(topic in low for topic in settings.sensitive_topics):
        state.route = "sensitive"
    elif _RECORD_NOUNS.search(q) and _RECORD_HINTS.search(q):
        state.route = "records"
    else:
        state.route = "policy"
    return state
