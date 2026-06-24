"""Layer 7 (Data): relational schema for the *structured* HR records that the
NL-to-SQL agent queries, plus governance tables (audit + lineage)."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200), index=True)
    country: Mapped[str] = mapped_column(String(2), default="PL")
    department: Mapped[str] = mapped_column(String(120), default="General")
    manager_external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    annual_leave_entitlement: Mapped[int] = mapped_column(Integer, default=26)
    leave: Mapped[list[LeaveRecord]] = relationship(back_populates="employee", cascade="all, delete-orphan")


class LeaveRecord(Base):
    __tablename__ = "leave_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    leave_type: Mapped[str] = mapped_column(String(40), default="annual")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    days: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="approved")
    employee: Mapped[Employee] = relationship(back_populates="leave")


class AuditLog(Base):
    """Layer 9: immutable audit trail of every answered request."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    trace_id: Mapped[str] = mapped_column(String(36), index=True)
    user_sub: Mapped[str] = mapped_column(String(120), index=True)
    role: Mapped[str] = mapped_column(String(40))
    question: Mapped[str] = mapped_column(Text)
    route: Mapped[str] = mapped_column(String(40))
    decision: Mapped[str] = mapped_column(String(40))
    sources: Mapped[str] = mapped_column(Text, default="")
    locale: Mapped[str] = mapped_column(String(2), default="en")


class ChunkLineage(Base):
    """Layer 7/9: provenance for every gold chunk -> enables traceability and
    GDPR Art.17 cascade erasure."""
    __tablename__ = "chunk_lineage"
    chunk_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_bronze: Mapped[str] = mapped_column(String(300))
    source_silver: Mapped[str] = mapped_column(String(300))
    version: Mapped[str] = mapped_column(String(40), default="v1")
    section: Mapped[str] = mapped_column(String(200), default="")
    locale: Mapped[str] = mapped_column(String(2), default="en")
    subject_external_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(String(20), default="active")


class Conversation(Base):
    """Per-user chat thread (ChatGPT/Claude-style history)."""
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_sub: Mapped[str] = mapped_column(String(120), index=True)
    title: Mapped[str] = mapped_column(String(200), default="New chat")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.id"
    )


class Message(Base):
    """A single user or assistant turn, persisted per user."""
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    user_sub: Mapped[str] = mapped_column(String(120), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    meta: Mapped[str] = mapped_column(Text, default="")  # JSON: route/validation/citations
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    conversation: Mapped[Conversation] = relationship(back_populates="messages")
