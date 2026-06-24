"""Layer 7 (Data): the medallion ingestion pipeline.

bronze  -> immutable raw document persisted to object storage
silver  -> cleaned + PII-de-identified text
gold    -> chunked, embedded, indexed in the vector store, with lineage rows

Returns a small report; safe to re-run (idempotent per source+version).
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.data.chunker import chunk_markdown
from app.data.lineage import chunk_id, provenance
from app.data.models_db import ChunkLineage
from app.security.pii import deidentify
from app.services.embeddings import get_embedder
from app.services.objectstore import get_objectstore
from app.services.vectorstore import get_vectorstore, make_point


@dataclass
class IngestReport:
    source: str
    version: str
    locale: str
    chunks: int
    pii_redactions: int
    bronze_uri: str


def ingest_document(session: Session, *, source_name: str, raw_text: str, version: str = "v1",
                    locale: str = "en", subject_external_id: str | None = None,
                    progress=None) -> IngestReport:
    objectstore = get_objectstore()
    embedder = get_embedder()
    store = get_vectorstore()

    # --- bronze: persist raw, untouched ---
    bronze_key = f"{version}/{locale}/{source_name}"
    bronze_uri = objectstore.put(bronze_key, raw_text.encode("utf-8"))

    # --- silver: clean + de-identify ---
    red = deidentify(raw_text)
    silver_text = red.text
    silver_name = f"silver::{bronze_key}"

    # --- gold: chunk + embed + index + lineage ---
    chunks = chunk_markdown(silver_text)
    # remove prior version of same source to keep the index consistent
    _purge_source(session, store, bronze_key)

    # Embed in batches so progress can be reported as "N of M chunks".
    total = len(chunks)
    if progress:
        progress(0, total)
    vectors = []
    _BATCH = 16
    for i in range(0, total, _BATCH):
        batch_texts = [c.text for c in chunks[i:i + _BATCH]]
        vectors.extend(embedder.embed(batch_texts))
        if progress:
            progress(min(i + _BATCH, total), total)

    points, lineage_rows = [], []
    for c, vec in zip(chunks, vectors, strict=True):
        cid = chunk_id(bronze_key, version, c.ordinal)
        payload = provenance(
            source_bronze=bronze_key, source_silver=silver_name, version=version,
            section=c.section, locale=locale, subject_external_id=subject_external_id,
        )
        points.append(make_point(cid, vec, c.text, payload))
        lineage_rows.append(ChunkLineage(chunk_id=cid, source_bronze=bronze_key,
                                         source_silver=silver_name, version=version,
                                         section=c.section, locale=locale,
                                         subject_external_id=subject_external_id, status="active"))
    if points:
        store.upsert(points)
        session.add_all(lineage_rows)
        session.commit()

    return IngestReport(source=bronze_key, version=version, locale=locale,
                        chunks=len(chunks), pii_redactions=red.count, bronze_uri=bronze_uri)


def _purge_source(session: Session, store, source_bronze: str) -> int:
    rows = session.query(ChunkLineage).filter(ChunkLineage.source_bronze == source_bronze).all()
    if not rows:
        return 0
    ids = [r.chunk_id for r in rows]
    store.delete(ids)
    for r in rows:
        session.delete(r)
    session.commit()
    return len(ids)
