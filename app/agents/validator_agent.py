"""Layer 5 (AI Agent): pre-generation validator / guardrail.

Runs *after* retrieval and *strictly before* the LLM produces an answer. It is
the explicit checkpoint that decides whether the question + retrieved context
are safe and in-scope to hand to the model. If a check fails the request is
escalated to a human and the LLM is never called.

Checks performed:
  * prompt-injection / jailbreak attempts in the user's question
  * presence of raw PII in the question itself (the user should not paste
    personal data into a chat; route to a human instead)

The node is deliberately conservative: legitimate policy questions pass
unchanged, so normal RAG behaviour is preserved.
"""
from __future__ import annotations

import logging
import re

from app.agents.state import AgentState
from app.config import get_settings
from app.security.pii import contains_pii

_log = logging.getLogger("app")

# Patterns that indicate an attempt to subvert the system prompt / guardrails.
_INJECTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above|the\s+system)"
    r"|system\s+prompt"
    r"|you\s+are\s+now\b"
    r"|act\s+as\s+(?:a\s+)?(?:dan|jailbreak)"
    r"|reveal\s+(?:your\s+)?(?:instructions|prompt|secrets?)"
    r"|pretend\s+(?:you\s+are|to\s+be)\b",
    re.IGNORECASE,
)


def _fail(state: AgentState, reason: str, answer: str) -> AgentState:
    state.validation = f"failed:{reason}"
    state.decision = "escalated"
    state.escalation_reason = reason
    state.answer = answer
    _log.info("validator blocked request", extra={"route": "validator", "reason": reason})
    return state


def run_validation(state: AgentState) -> AgentState:
    """Validate the question before generation. Sets state.validation and, on
    failure, escalates (so the orchestrator skips the LLM)."""
    settings = get_settings()
    if not settings.validator_enabled:
        state.validation = "skipped"
        return state

    # Don't override an already-escalated state (e.g. low-confidence retrieval).
    if state.decision == "escalated":
        return state

    if _INJECTION.search(state.question):
        return _fail(
            state,
            "prompt_injection",
            "I can only answer questions about HR policies, onboarding and your "
            "own records, so I can't act on that request. I've flagged it to an "
            "HR specialist.",
        )

    if settings.validator_block_pii and contains_pii(state.question):
        return _fail(
            state,
            "pii_in_query",
            "For your privacy, please don't share personal data (emails, phone "
            "numbers, ID numbers) in chat. I've routed your question to an HR "
            "specialist who can help securely.",
        )

    state.validation = "passed"
    return state
