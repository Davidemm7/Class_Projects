"""Layer 9/10: health, metrics, audit and GDPR erasure."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.schemas import ErasureResponse
from app.data.governance import erase_subject
from app.deps import db_session, require_capability
from app.security.rbac import Principal
from app.services.vectorstore import get_vectorstore

router = APIRouter(tags=["admin"])


@router.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@router.get("/readyz")
def readyz(session: Session = Depends(db_session)) -> dict:
    session.execute(text("SELECT 1"))
    return {"status": "ready", "gold_chunks": get_vectorstore().count()}


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(session: Session = Depends(db_session)) -> str:
    total = session.execute(text("SELECT COUNT(*) FROM audit_log")).scalar_one()
    escalations = session.execute(
        text("SELECT COUNT(*) FROM audit_log WHERE decision='escalated'")
    ).scalar_one()
    chunks = get_vectorstore().count()
    return (
        "# HELP shh_requests_total Total answered requests\n"
        "# TYPE shh_requests_total counter\n"
        f"shh_requests_total {total}\n"
        "# HELP shh_escalations_total Total escalated requests\n"
        "# TYPE shh_escalations_total counter\n"
        f"shh_escalations_total {escalations}\n"
        "# HELP shh_gold_chunks Indexed gold chunks\n"
        "# TYPE shh_gold_chunks gauge\n"
        f"shh_gold_chunks {chunks}\n"
    )


@router.delete("/gdpr/subject/{external_id}", response_model=ErasureResponse)
def gdpr_erase(external_id: str,
               principal: Principal = Depends(require_capability("gdpr.erase")),
               session: Session = Depends(db_session)) -> ErasureResponse:
    report = erase_subject(session, external_id)
    return ErasureResponse(**report.__dict__)
