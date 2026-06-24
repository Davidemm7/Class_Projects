"""Layer 9 (Security & Governance): append audit records."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.data.models_db import AuditLog


def write_audit(session: Session, *, trace_id: str, user_sub: str, role: str, question: str,
                route: str, decision: str, sources: list[str], locale: str) -> None:
    session.add(AuditLog(
        trace_id=trace_id, user_sub=user_sub, role=role, question=question,
        route=route, decision=decision, sources=",".join(sources), locale=locale,
    ))
    session.commit()
