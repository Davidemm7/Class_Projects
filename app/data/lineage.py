"""Layer 7/9: build the deterministic chunk_id and provenance payload that
travels with every gold chunk and powers traceability + GDPR erasure."""
from __future__ import annotations

import hashlib


def chunk_id(source_bronze: str, version: str, ordinal: int) -> str:
    raw = f"{source_bronze}|{version}|{ordinal}".encode()
    return hashlib.sha1(raw).hexdigest()[:24]  # noqa: S324 - id only, not security


def provenance(*, source_bronze: str, source_silver: str, version: str, section: str,
               locale: str, subject_external_id: str | None) -> dict:
    return {
        "source_bronze": source_bronze,
        "source_silver": source_silver,
        "version": version,
        "section": section,
        "locale": locale,
        "subject_external_id": subject_external_id,
    }
