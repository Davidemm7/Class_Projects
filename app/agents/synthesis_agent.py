"""Layer 5: final synthesis / formatting agent."""
from __future__ import annotations

from app.agents.state import AgentState


def synthesize(state: AgentState) -> AgentState:
    if state.decision == "escalated":
        return state
    if state.route == "policy" and not state.citations and state.answer:
        # grounded answers should carry citations; if none, be transparent
        state.answer += "\n\n(Note: no specific policy passage matched strongly.)"
    return state
