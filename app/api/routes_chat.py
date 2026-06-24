"""Layer 2/4/5: conversational endpoints (blocking + streaming) with persistence."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agents.graph import answer_question, answer_question_events
from app.api.schemas import AskRequest, AskResponse
from app.data import conversations as repo
from app.deps import db_session, require_capability
from app.security.rbac import Principal

router = APIRouter(tags=["chat"])


def _persist(session: Session, user_sub: str, conv_id: int | None, question: str, state) -> int:
    if conv_id is None or repo.get_conversation(session, user_sub, conv_id) is None:
        conv_id = repo.create_conversation(session, user_sub, question).id
    repo.add_message(session, user_sub, conv_id, "user", question)
    repo.add_message(
        session, user_sub, conv_id, "assistant", state.answer,
        meta={
            "route": state.route, "decision": state.decision,
            "validation": state.validation, "model": state.model,
            "confidence": round(state.confidence, 3), "locale": state.locale,
            "escalation_reason": state.escalation_reason, "citations": state.citations,
        },
    )
    return conv_id


def _response(state, conv_id: int) -> AskResponse:
    return AskResponse(
        trace_id=state.trace_id, route=state.route, decision=state.decision,
        validation=state.validation, model=state.model, locale=state.locale,
        answer=state.answer, confidence=round(state.confidence, 3), citations=state.citations,
        sources=state.sources, escalation_reason=state.escalation_reason, conversation_id=conv_id,
    )


@router.post("/ask", response_model=AskResponse)
def ask(req: AskRequest, principal: Principal = Depends(require_capability("rag.query")),
        session: Session = Depends(db_session)) -> AskResponse:
    state = answer_question(req.question, principal, session)
    conv_id = _persist(session, principal.sub, req.conversation_id, req.question, state)
    return _response(state, conv_id)


@router.post("/ask/stream")
def ask_stream(req: AskRequest, principal: Principal = Depends(require_capability("rag.query")),
               session: Session = Depends(db_session)) -> StreamingResponse:
    def event_stream():
        final_state = None
        for ev in answer_question_events(req.question, principal, session):
            if ev.get("stage") == "final":
                final_state = ev["state"]
                break
            yield f"data: {json.dumps(ev)}\n\n"
        conv_id = _persist(session, principal.sub, req.conversation_id, req.question, final_state)
        payload = _response(final_state, conv_id).model_dump()
        payload["stage"] = "done"
        yield f"data: {json.dumps(payload)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
