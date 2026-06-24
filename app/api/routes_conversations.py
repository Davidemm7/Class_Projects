"""Layer 4: per-user conversation history + message search endpoints."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import (
    ConversationOut,
    MessageOut,
    NewConversationRequest,
    SearchHit,
)
from app.data import conversations as repo
from app.deps import current_principal, db_session
from app.security.rbac import Principal

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _msg_out(m) -> MessageOut:
    meta = json.loads(m.meta) if m.meta else {}
    return MessageOut(id=m.id, role=m.role, content=m.content, meta=meta,
                      created_at=m.created_at.isoformat() if m.created_at else "")


@router.get("", response_model=list[ConversationOut])
def list_conversations(principal: Principal = Depends(current_principal),
                       session: Session = Depends(db_session)) -> list[ConversationOut]:
    return [
        ConversationOut(id=c.id, title=c.title,
                        updated_at=c.updated_at.isoformat() if c.updated_at else "")
        for c in repo.list_conversations(session, principal.sub)
    ]


@router.post("", response_model=ConversationOut)
def create_conversation(req: NewConversationRequest,
                        principal: Principal = Depends(current_principal),
                        session: Session = Depends(db_session)) -> ConversationOut:
    c = repo.create_conversation(session, principal.sub, req.title or "New chat")
    return ConversationOut(id=c.id, title=c.title,
                           updated_at=c.updated_at.isoformat() if c.updated_at else "")


@router.get("/{conv_id}/messages", response_model=list[MessageOut])
def get_messages(conv_id: int, principal: Principal = Depends(current_principal),
                 session: Session = Depends(db_session)) -> list[MessageOut]:
    if repo.get_conversation(session, principal.sub, conv_id) is None:
        raise HTTPException(404, "conversation not found")
    return [_msg_out(m) for m in repo.get_messages(session, principal.sub, conv_id)]


@router.patch("/{conv_id}", response_model=ConversationOut)
def rename_conversation(conv_id: int, req: NewConversationRequest,
                        principal: Principal = Depends(current_principal),
                        session: Session = Depends(db_session)) -> ConversationOut:
    if not repo.rename_conversation(session, principal.sub, conv_id, req.title):
        raise HTTPException(404, "conversation not found")
    c = repo.get_conversation(session, principal.sub, conv_id)
    return ConversationOut(id=c.id, title=c.title,
                           updated_at=c.updated_at.isoformat() if c.updated_at else "")


@router.delete("/{conv_id}")
def delete_conversation(conv_id: int, principal: Principal = Depends(current_principal),
                        session: Session = Depends(db_session)) -> dict:
    if not repo.delete_conversation(session, principal.sub, conv_id):
        raise HTTPException(404, "conversation not found")
    return {"deleted": conv_id}


search_router = APIRouter(tags=["conversations"])


@search_router.get("/search", response_model=list[SearchHit])
def search(q: str, principal: Principal = Depends(current_principal),
           session: Session = Depends(db_session)) -> list[SearchHit]:
    if not q or not q.strip():
        return []
    hits = repo.search_messages(session, principal.sub, q)
    return [
        SearchHit(conversation_id=m.conversation_id, message_id=m.id, role=m.role,
                  snippet=m.content[:160])
        for m in hits
    ]
