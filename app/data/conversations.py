"""Layer 7 (Data): persistence for per-user chat history + message search."""
from __future__ import annotations

import json

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.data.models_db import Conversation, Message


def list_conversations(session: Session, user_sub: str) -> list[Conversation]:
    stmt = (
        select(Conversation)
        .where(Conversation.user_sub == user_sub)
        .order_by(Conversation.updated_at.desc())
    )
    return list(session.scalars(stmt))


def create_conversation(session: Session, user_sub: str, title: str = "New chat") -> Conversation:
    conv = Conversation(user_sub=user_sub, title=title[:200] or "New chat")
    session.add(conv)
    session.commit()
    session.refresh(conv)
    return conv


def get_conversation(session: Session, user_sub: str, conv_id: int) -> Conversation | None:
    conv = session.get(Conversation, conv_id)
    if conv is None or conv.user_sub != user_sub:
        return None
    return conv


def delete_conversation(session: Session, user_sub: str, conv_id: int) -> bool:
    conv = get_conversation(session, user_sub, conv_id)
    if conv is None:
        return False
    session.delete(conv)
    session.commit()
    return True


def rename_conversation(session: Session, user_sub: str, conv_id: int, title: str) -> bool:
    conv = get_conversation(session, user_sub, conv_id)
    if conv is None:
        return False
    conv.title = (title.strip() or "Untitled")[:200]
    session.commit()
    return True


def add_message(
    session: Session,
    user_sub: str,
    conv_id: int,
    role: str,
    content: str,
    meta: dict | None = None,
) -> Message:
    msg = Message(
        conversation_id=conv_id,
        user_sub=user_sub,
        role=role,
        content=content,
        meta=json.dumps(meta) if meta else "",
    )
    session.add(msg)
    # bump the conversation so it sorts to the top
    conv = session.get(Conversation, conv_id)
    if conv is not None and conv.title == "New chat" and role == "user":
        conv.title = content[:60] + ("…" if len(content) > 60 else "")
    session.commit()
    session.refresh(msg)
    return msg


def get_messages(session: Session, user_sub: str, conv_id: int) -> list[Message]:
    conv = get_conversation(session, user_sub, conv_id)
    if conv is None:
        return []
    stmt = (
        select(Message)
        .where(Message.conversation_id == conv_id)
        .order_by(Message.id.asc())
    )
    return list(session.scalars(stmt))


def search_messages(session: Session, user_sub: str, query: str, limit: int = 50) -> list[Message]:
    q = f"%{query.strip()}%"
    stmt = (
        select(Message)
        .where(Message.user_sub == user_sub)
        .where(Message.content.ilike(q))
        .order_by(Message.id.desc())
        .limit(limit)
    )
    return list(session.scalars(stmt))
