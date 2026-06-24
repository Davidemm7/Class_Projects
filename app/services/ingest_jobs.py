"""In-memory registry for background document-ingestion jobs.

Lets /ingest/file return immediately and process large PDFs (extraction, OCR,
embedding) in the background so the upload request can't time out. Single
process (local overlay runs replicas:1), so an in-memory dict is sufficient;
for multi-replica deployments this should move to a shared store / queue.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field

_MAX_AGE = 3600.0  # forget finished jobs after an hour


@dataclass
class IngestJob:
    id: str
    filename: str
    status: str = "processing"  # processing | done | error
    stage: str = "queued"       # queued | extracting | embedding | done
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
    created_at: float = field(default_factory=time.time)


_JOBS: dict[str, IngestJob] = {}
_LOCK = threading.Lock()


def _prune_locked() -> None:
    now = time.time()
    for key in [k for k, v in _JOBS.items() if now - v.created_at > _MAX_AGE]:
        _JOBS.pop(key, None)


def create_job(filename: str, version: str, locale: str, conversation_id: int | None) -> IngestJob:
    with _LOCK:
        _prune_locked()
        job = IngestJob(id=uuid.uuid4().hex, filename=filename, version=version,
                        locale=locale, conversation_id=conversation_id)
        _JOBS[job.id] = job
        return job


def get_job(job_id: str) -> IngestJob | None:
    with _LOCK:
        return _JOBS.get(job_id)


def update_job(job_id: str, **fields) -> IngestJob | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job:
            for k, v in fields.items():
                setattr(job, k, v)
        return job
