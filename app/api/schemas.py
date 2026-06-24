"""Layer 4: request/response models."""
from __future__ import annotations

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = None


class Citation(BaseModel):
    n: int
    section: str = ""
    source: str = ""
    version: str = ""
    score: float = 0.0


class AskResponse(BaseModel):
    trace_id: str
    route: str
    decision: str
    validation: str = ""
    model: str = ""
    locale: str
    answer: str
    confidence: float = 0.0
    citations: list[Citation] = []
    sources: list[str] = []
    escalation_reason: str = ""
    conversation_id: int | None = None


class NewConversationRequest(BaseModel):
    title: str = "New chat"


class ConversationOut(BaseModel):
    id: int
    title: str
    updated_at: str = ""


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    meta: dict = {}
    created_at: str = ""


class SearchHit(BaseModel):
    conversation_id: int
    message_id: int
    role: str
    snippet: str


class IngestRequest(BaseModel):
    source_name: str
    text: str
    version: str = "v1"
    locale: str = "en"
    subject_external_id: str | None = None


class IngestResponse(BaseModel):
    source: str
    version: str
    locale: str
    chunks: int
    pii_redactions: int
    bronze_uri: str
    extracted_text: str = ""
    conversation_id: int | None = None


class IngestJobAck(BaseModel):
    job_id: str
    status: str
    conversation_id: int | None = None
    source: str | None = None


class IngestJobStatus(BaseModel):
    job_id: str
    status: str
    stage: str = ""
    error: str | None = None
    source: str | None = None
    chunks: int = 0
    embedded: int = 0
    total_chunks: int = 0
    ocr_page: int = 0
    ocr_total: int = 0
    pii_redactions: int = 0
    version: str = "v1"
    locale: str = "en"
    conversation_id: int | None = None
    extracted_text: str = ""


class LoginRequest(BaseModel):
    sub: str = "alice"
    name: str = "Alice Nowak"
    role: str = "employee"
    external_id: str | None = "E1001"


class PasswordLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    external_id: str | None = None


class ErasureResponse(BaseModel):
    subject_external_id: str
    gold_chunks_deleted: int
    bronze_objects_deleted: int
    records_deleted: int
