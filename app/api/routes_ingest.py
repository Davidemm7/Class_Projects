"""Layer 4/7: ingestion endpoints (HR/admin only).

Supports raw-text ingestion and multi-format file upload (txt, md, csv, json,
docx, pdf, xlsx). Text is extracted, then passed through the standard
bronze->silver->gold ingestion pipeline.
"""
from __future__ import annotations

import io

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.schemas import IngestJobAck, IngestJobStatus, IngestRequest, IngestResponse
from app.data.pipeline import ingest_document
from app.deps import db_session, require_capability
from app.security.rbac import Principal

router = APIRouter(prefix="/ingest", tags=["ingest"])

TEXT_EXT = (".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".log", ".rst")


def _ocr_pdf(data: bytes, progress=None) -> str:
    """OCR a scanned (image-only) PDF. Requires tesseract + poppler (in the image)."""
    try:
        import pytesseract
        from pdf2image import convert_from_bytes
    except Exception:  # noqa: BLE001 - OCR libs not installed
        return ""
    try:
        pages = convert_from_bytes(data, dpi=200)
        total = len(pages)
        if progress:
            progress(0, total)
        out = []
        for i, page in enumerate(pages, start=1):
            out.append(pytesseract.image_to_string(page))
            if progress:
                progress(i, total)
        return "\n".join(out)
    except Exception:  # noqa: BLE001 - tesseract/poppler binary missing
        return ""


def extract_text(filename: str, data: bytes, ocr_progress=None) -> str:
    """Extract plain text from an uploaded document by extension."""
    name = (filename or "").lower()
    if name.endswith(TEXT_EXT):
        return data.decode("utf-8", errors="replace")
    if name.endswith(".docx"):
        try:
            from docx import Document  # python-docx
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, "DOCX support unavailable on the server") from exc
        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(p for p in parts if p)
    if name.endswith(".pdf"):
        try:
            from pypdf import PdfReader
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, "PDF support unavailable on the server") from exc
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        if text.strip():
            return text
        # No text layer -> likely a scanned PDF. Fall back to OCR.
        from app.config import get_settings
        if get_settings().ocr_enabled:
            ocr = _ocr_pdf(data, progress=ocr_progress)
            if ocr.strip():
                return ocr
        return text  # empty; caller raises a clear 400
    if name.endswith((".xlsx", ".xlsm")):
        try:
            from openpyxl import load_workbook
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, "XLSX support unavailable on the server") from exc
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        lines: list[str] = []
        for ws in wb.worksheets:
            lines.append(f"# Sheet: {ws.title}")
            for row in ws.iter_rows(values_only=True):
                cells = [str(c) for c in row if c is not None]
                if cells:
                    lines.append(" | ".join(cells))
        return "\n".join(lines)
    # Fallback: best-effort decode
    return data.decode("utf-8", errors="replace")


@router.post("", response_model=IngestResponse)
def ingest(req: IngestRequest, principal: Principal = Depends(require_capability("ingest.write")),
           session: Session = Depends(db_session)) -> IngestResponse:
    report = ingest_document(session, source_name=req.source_name, raw_text=req.text,
                             version=req.version, locale=req.locale,
                             subject_external_id=req.subject_external_id)
    return IngestResponse(**report.__dict__)


def _process_upload(job_id: str, data: bytes, fname: str, version: str,
                    locale: str, conv_id: int, sub: str) -> None:
    """Runs in a background threadpool: extract -> ingest -> persist message."""
    from app.data.db import SessionLocal
    from app.data import conversations as repo
    from app.services import ingest_jobs as jobs

    jobs.update_job(job_id, stage="extracting")
    session = SessionLocal()
    try:
        def _ocr_progress(page: int, total: int) -> None:
            jobs.update_job(job_id, ocr_page=page, ocr_total=total)

        text = extract_text(fname, data, ocr_progress=_ocr_progress)
        if not text.strip():
            jobs.update_job(job_id, status="error",
                            error="could not extract any text from this file")
            return
        jobs.update_job(job_id, stage="embedding")

        def _progress(done: int, total: int) -> None:
            jobs.update_job(job_id, embedded=done, total_chunks=total)

        report = ingest_document(session, source_name=fname, raw_text=text,
                                 version=version, locale=locale, progress=_progress)
        # Only now that ingestion succeeded do we add the chat messages, so a
        # half-processed / failed upload never shows as "Uploaded" in the thread.
        repo.add_message(session, sub, conv_id, "user", f"📎 Uploaded document: {fname}")
        repo.add_message(
            session, sub, conv_id, "assistant", text,
            meta={"kind": "document", "source": report.source, "chunks": report.chunks,
                  "pii_redactions": report.pii_redactions, "version": version, "locale": locale},
        )
        jobs.update_job(job_id, status="done", stage="done", source=report.source,
                        chunks=report.chunks, pii_redactions=report.pii_redactions,
                        extracted_text=text)
    except Exception as exc:  # noqa: BLE001
        jobs.update_job(job_id, status="error", error=str(exc)[:300])
    finally:
        session.close()


@router.post("/file", response_model=IngestJobAck)
async def ingest_file(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    version: str = Form("v1"),
    locale: str = Form("en"),
    conversation_id: int | None = Form(None),
    principal: Principal = Depends(require_capability("ingest.write")),
    session: Session = Depends(db_session),
) -> IngestJobAck:
    data = await file.read()
    if not data:
        raise HTTPException(400, "empty file")
    fname = file.filename or "upload"

    from app.data import conversations as repo
    from app.services import ingest_jobs as jobs

    conv_id = conversation_id
    if conv_id is None or repo.get_conversation(session, principal.sub, conv_id) is None:
        conv_id = repo.create_conversation(session, principal.sub, f"Document: {fname}").id
    # NOTE: the "📎 Uploaded document" chat message is added by the background
    # task only after ingestion succeeds (see _process_upload), so it never shows
    # while the PDF is still being processed or if processing fails.

    job = jobs.create_job(fname, version, locale, conv_id)
    # Heavy work (OCR + embedding) runs after the response is sent, so large
    # PDFs can't time out the upload request.
    background.add_task(_process_upload, job.id, data, fname, version, locale, conv_id, principal.sub)
    return IngestJobAck(job_id=job.id, status="processing", conversation_id=conv_id, source=fname)


@router.get("/file/status/{job_id}", response_model=IngestJobStatus)
def ingest_file_status(
    job_id: str,
    principal: Principal = Depends(require_capability("ingest.write")),
) -> IngestJobStatus:
    from app.services import ingest_jobs as jobs

    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, "unknown or expired job")
    return IngestJobStatus(
        job_id=job.id, status=job.status, stage=job.stage, error=job.error,
        source=job.source, chunks=job.chunks, embedded=job.embedded,
        total_chunks=job.total_chunks, ocr_page=job.ocr_page, ocr_total=job.ocr_total,
        pii_redactions=job.pii_redactions,
        version=job.version, locale=job.locale, conversation_id=job.conversation_id,
        extracted_text=job.extracted_text,
    )
