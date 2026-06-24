"""Layer 5: structured-records agent (safe NL-to-SQL)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.agents.state import AgentState
from app.security.rbac import Principal
from app.services.records import answer_record_question


def run_records(state: AgentState, session: Session, principal: Principal) -> AgentState:
    result = answer_record_question(session, state.question, principal)
    if not result.matched:
        # not a record question after all -> signal caller to try policy RAG
        state.route = "policy"
        return state
    state.answer = result.text
    state.record_data = result.data
    state.sources = ["hr_records_db"]
    return state
