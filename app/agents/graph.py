"""Layer 5 (AI Agent): the orchestrator.

Wires router -> {records | policy(RAG) | sensitive-escalation} -> synthesis.
The policy path is explicit: retrieve -> validate -> generate, so the guardrail
(validator) is a first-class node that always runs *before* the LLM.

Uses LangGraph (a StateGraph with conditional edges) when it is installed and
SHH_USE_LANGGRAPH=true; otherwise an equivalent plain-Python orchestrator runs
the same nodes. Both produce an identical AgentState and both implement
human-in-the-loop escalation for sensitive, low-confidence, or blocked questions.
"""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.agents.nl2sql_agent import run_records
from app.agents.rag_agent import generate, is_greeting, retrieve_context
from app.agents.router_agent import route
from app.agents.state import AgentState
from app.agents.synthesis_agent import synthesize
from app.agents.validator_agent import run_validation
from app.config import get_settings
from app.security.audit import write_audit
from app.security.rbac import Principal


def _escalate_sensitive(state: AgentState) -> AgentState:
    state.decision = "escalated"
    state.escalation_reason = "sensitive_topic"
    state.answer = (
        "This looks like a sensitive matter. For your privacy I won't handle it "
        "automatically — I've created a confidential hand-off to an HR specialist "
        "who will reach out to you directly."
    )
    return state


def _greet(state: AgentState) -> AgentState:
    q = state.question.strip().lower()
    if state.locale == "pl":
        if "dzięk" in q:
            msg = "Nie ma za co! Czy mogę jeszcze w czymś pomóc?"
        elif any(w in q for w in ("do widzenia", "żegnaj", "pa ")):
            msg = "Do zobaczenia! Wróć, gdy będziesz potrzebować pomocy."
        else:
            msg = "Cześć! W czym mogę pomóc?"
    elif any(w in q for w in ("thank", "thx")):
        msg = "You're welcome! Is there anything else I can help with?"
    elif any(w in q for w in ("bye", "goodbye", "see you")):
        msg = "Goodbye! Feel free to come back anytime."
    else:
        msg = "Hello! How can I assist you today?"
    state.route = "smalltalk"
    state.decision = "answered"
    state.model = "smalltalk"
    state.answer = msg
    state.citations = []
    state.confidence = 0.0
    return state


def _run_plain(state: AgentState, session: Session, principal: Principal) -> AgentState:
    route(state)
    if state.route == "sensitive":
        return _escalate_sensitive(state)
    if is_greeting(state.question):
        return _greet(state)
    if state.route == "records":
        run_records(state, session, principal)
        if state.route == "records":  # handled as a record lookup
            return synthesize(state)
    # policy / fallback path: retrieve -> validate -> generate
    retrieve_context(state)
    if state.decision != "escalated":
        run_validation(state)
    if state.decision != "escalated":
        generate(state)
    return synthesize(state)


def _run_langgraph(state: AgentState, session: Session, principal: Principal) -> AgentState:
    try:
        from langgraph.graph import END, StateGraph  # lazy
    except Exception:  # pragma: no cover - optional dep
        return _run_plain(state, session, principal)

    sg: StateGraph = StateGraph(dict)

    def n_router(s: dict) -> dict:
        route(s["state"])
        if s["state"].route != "sensitive" and is_greeting(s["state"].question):
            s["state"].route = "smalltalk"
        return s

    def n_smalltalk(s: dict) -> dict:
        _greet(s["state"])
        return s

    def n_records(s: dict) -> dict:
        run_records(s["state"], session, principal)
        return s

    def n_retrieve(s: dict) -> dict:
        retrieve_context(s["state"])
        return s

    def n_validate(s: dict) -> dict:
        run_validation(s["state"])
        return s

    def n_generate(s: dict) -> dict:
        generate(s["state"])
        return s

    def n_sensitive(s: dict) -> dict:
        _escalate_sensitive(s["state"])
        return s

    def n_synth(s: dict) -> dict:
        synthesize(s["state"])
        return s

    sg.add_node("router", n_router)
    sg.add_node("records", n_records)
    sg.add_node("retrieve", n_retrieve)
    sg.add_node("validate", n_validate)
    sg.add_node("generate", n_generate)
    sg.add_node("sensitive", n_sensitive)
    sg.add_node("smalltalk", n_smalltalk)
    sg.add_node("synthesize", n_synth)
    sg.set_entry_point("router")

    def after_router(s: dict) -> str:
        return s["state"].route

    sg.add_conditional_edges("router", after_router,
                             {"sensitive": "sensitive", "smalltalk": "smalltalk",
                              "records": "records", "policy": "retrieve"})

    def after_records(s: dict) -> str:
        return "retrieve" if s["state"].route == "policy" else "synthesize"

    sg.add_conditional_edges("records", after_records,
                             {"retrieve": "retrieve", "synthesize": "synthesize"})

    def after_retrieve(s: dict) -> str:
        # Skip the LLM entirely if retrieval already escalated (low confidence).
        return "synthesize" if s["state"].decision == "escalated" else "validate"

    sg.add_conditional_edges("retrieve", after_retrieve,
                             {"validate": "validate", "synthesize": "synthesize"})

    def after_validate(s: dict) -> str:
        # The guardrail decides whether the LLM runs.
        return "synthesize" if s["state"].decision == "escalated" else "generate"

    sg.add_conditional_edges("validate", after_validate,
                             {"generate": "generate", "synthesize": "synthesize"})

    sg.add_edge("generate", "synthesize")
    sg.add_edge("sensitive", "synthesize")
    sg.add_edge("smalltalk", "synthesize")
    sg.add_edge("synthesize", END)

    app = sg.compile()
    out = app.invoke({"state": state})
    return out["state"]


def answer_question(question: str, principal: Principal, session: Session) -> AgentState:
    settings = get_settings()
    state = AgentState(question=question, trace_id=str(uuid.uuid4()))
    if settings.use_langgraph:
        state = _run_langgraph(state, session, principal)
    else:
        state = _run_plain(state, session, principal)
    write_audit(session, trace_id=state.trace_id, user_sub=principal.sub, role=principal.role.value,
                question=question, route=state.route, decision=state.decision,
                sources=state.sources, locale=state.locale)
    return state


def answer_question_events(question: str, principal: Principal, session: Session):
    """Generator version that yields {'stage': ...} events as each node runs,
    then a final {'stage': 'final', 'state': AgentState}. Powers SSE so the UI
    shows real pipeline progress (and the real model chosen) live."""
    from app.agents.rag_agent import generate, is_greeting, retrieve_context
    from app.agents.validator_agent import run_validation
    from app.agents.nl2sql_agent import run_records
    from app.agents.router_agent import route
    from app.agents.synthesis_agent import synthesize
    from app.services.model_router import select_models

    state = AgentState(question=question, trace_id=str(uuid.uuid4()))

    yield {"stage": "router"}
    route(state)

    if state.route == "sensitive":
        yield {"stage": "sensitive"}
        _escalate_sensitive(state)
    elif is_greeting(question):
        _greet(state)
    elif state.route == "records":
        yield {"stage": "records"}
        run_records(state, session, principal)
        if state.route != "records":  # reclassified to policy
            yield from _policy_events(state, select_models, retrieve_context, run_validation, generate)
    else:
        yield from _policy_events(state, select_models, retrieve_context, run_validation, generate)

    synthesize(state)
    write_audit(session, trace_id=state.trace_id, user_sub=principal.sub, role=principal.role.value,
                question=question, route=state.route, decision=state.decision,
                sources=state.sources, locale=state.locale)
    yield {"stage": "final", "state": state}


def _policy_events(state, select_models, retrieve_context, run_validation, generate):
    from app.services.generation import generate_answer_events  # lazy
    yield {"stage": "retrieve"}
    retrieve_context(state)
    if state.decision == "escalated":
        return
    yield {"stage": "validate"}
    run_validation(state)
    if state.decision == "escalated":
        return
    # Drive generation step-by-step so each model attempt is shown (and the
    # spinner updates when it escalates to the stronger model).
    result = None
    for kind, payload in generate_answer_events(state.question, state.retrieved, state.locale):
        if kind == "attempt":
            yield {"stage": "generate", "model": payload}
        else:
            result = payload
    if result is not None:
        state.answer = result.text
        state.citations = result.citations
        state.sources = sorted({c["source"] for c in result.citations})
        state.model = result.model
        if result.model == "escalated":
            state.decision = "escalated"
            state.escalation_reason = "model_no_answer"
