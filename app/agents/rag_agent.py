"""Layer 5: retrieval-augmented policy agent.

Split into explicit steps so the validator can run between them:
  retrieve_context()  -> fetch + (soft) confidence gate
  generate()          -> call the LLM on the (possibly empty) context

Behaviour for low-confidence / greeting-style inputs:
  * If an LLM (Qwen/Mistral) is online, we DO NOT hard-escalate — we let the
    model answer (it is prompt-constrained to decline if the answer isn't in
    context, and can handle greetings/small talk).
  * Only when no model is online do we escalate to a human, because the
    deterministic extractive generator can't answer those gracefully.
"""
from __future__ import annotations

import re

from app.agents.state import AgentState
from app.config import get_settings
from app.services.embeddings import confidence_threshold
from app.services.generation import generate_answer
from app.services.model_router import any_model_available
from app.services.retrieval import retrieve

# Greetings / courtesies / acknowledgements (EN + a little PL/FR) that the model
# should handle conversationally even with no policy context.
_SMALLTALK = re.compile(
    r"^(hi|hello|hey+|yo|hiya|good\s+(morning|afternoon|evening)|how are you|"
    r"thanks?|thank you|thx|ok(ay)?|cool|nice|bye|goodbye|see you|"
    r"cześć|dzień dobry|dziękuję|bonjour|salut|merci|au revoir)\b",
    re.IGNORECASE,
)


def is_smalltalk(question: str) -> bool:
    q = question.strip()
    if _SMALLTALK.match(q):
        return True
    # 1-2 word low-content inputs are almost always greetings/acknowledgements;
    # real short policy terms retrieve well and never reach this gate.
    return len(re.findall(r"\w+", q)) <= 2


def is_greeting(question: str) -> bool:
    """Strict greeting/courtesy match only (NOT the 1-2 word rule), used to give a
    short canned reply instead of running the RAG pipeline."""
    return bool(_SMALLTALK.match(question.strip()))


def retrieve_context(state: AgentState) -> AgentState:
    settings = get_settings()
    result = retrieve(state.question, locale=state.locale)
    state.confidence = result.top_score
    state.retrieved = result.chunks  # may be empty
    low = (not result.chunks) or (result.top_score < confidence_threshold())
    if low:
        # Let the model handle greetings/small talk when one is online; otherwise
        # block out-of-scope requests (not found in the HR knowledge base).
        if any_model_available() and is_smalltalk(state.question):
            return state
        state.decision = "escalated"
        state.escalation_reason = "out_of_scope"
        state.answer = (
            "I can only help with HR and onboarding questions for the company, and "
            "I couldn't find this in the approved HR policies. If you think it should "
            "be covered, please contact HR and they'll be able to help."
        )
    return state


def generate(state: AgentState) -> AgentState:
    if state.decision == "escalated":
        return state
    # Generate even when retrieved is empty: the LLM can greet / decline per its
    # system prompt, and the extractive fallback abstains gracefully.
    gen = generate_answer(state.question, state.retrieved, locale=state.locale)
    state.answer = gen.text
    state.citations = gen.citations
    state.sources = sorted({c["source"] for c in gen.citations})
    state.model = gen.model
    if gen.model == "escalated":
        state.decision = "escalated"
        state.escalation_reason = "model_no_answer"
    return state


def run_rag(state: AgentState) -> AgentState:
    from app.agents.validator_agent import run_validation  # avoid import cycle

    retrieve_context(state)
    if state.decision == "escalated":
        return state
    run_validation(state)
    if state.decision == "escalated":
        return state
    return generate(state)
