"""Layer 9 (Governance): GDPR Article-17 cascade erasure.

The same lineage metadata that powers answer traceability is used to erase a
data subject everywhere they appear: gold vectors -> lineage rows -> bronze
objects -> structured records. Returns a deletion report for the audit trail.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.data.models_db import ChunkLineage
from app.services.objectstore import get_objectstore
from app.services.vectorstore import get_vectorstore


@dataclass
class ErasureReport:
    subject_external_id: str
    gold_chunks_deleted: int
    bronze_objects_deleted: int
    records_deleted: int


def erase_subject(session: Session, subject_external_id: str) -> ErasureReport:
    store = get_vectorstore()
    objectstore = get_objectstore()

    rows = session.query(ChunkLineage).filter(
        ChunkLineage.subject_external_id == subject_external_id
    ).all()
    chunk_ids = [r.chunk_id for r in rows]
    bronze_keys = {r.source_bronze for r in rows}

    gold_deleted = store.delete(chunk_ids) if chunk_ids else 0
    for r in rows:
        session.delete(r)

    bronze_deleted = 0
    for key in bronze_keys:
        try:
            objectstore.delete(key)
            bronze_deleted += 1
        except Exception:  # noqa: BLE001
            pass

    # structured records (employee + cascade leave)
    records_deleted = session.execute(
        text("DELETE FROM employees WHERE external_id = :eid"),
        {"eid": subject_external_id},
    ).rowcount or 0
    session.commit()

    return ErasureReport(
        subject_external_id=subject_external_id,
        gold_chunks_deleted=gold_deleted,
        bronze_objects_deleted=bronze_deleted,
        records_deleted=int(records_deleted),
    )
