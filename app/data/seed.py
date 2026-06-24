"""Layer 7 (Data): create tables, seed structured records, and ingest the
bilingual sample policy/onboarding documents through the medallion pipeline.

Idempotent: safe to run on every startup in dev.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from sqlalchemy.orm import Session

from app.data.db import SessionLocal, engine
from app.data.models_db import Base, Employee, LeaveRecord
from app.data.pipeline import ingest_document

SAMPLES = Path(__file__).parent / "samples"
_SEED_DOCS = [
    ("policy_leave_en.md", "en", None),
    ("onboarding_en.md", "en", None),
    ("policy_leave_pl.md", "pl", None),
]


def seed_records(session: Session) -> None:
    if session.query(Employee).count() > 0:
        return
    alice = Employee(external_id="E1001", full_name="Alice Nowak", email="alice@example.com",
                     country="PL", department="Engineering", manager_external_id="E2001",
                     annual_leave_entitlement=26)
    bob = Employee(external_id="E1002", full_name="Bob Kowalski", email="bob@example.com",
                   country="PL", department="Engineering", manager_external_id="E2001",
                   annual_leave_entitlement=26)
    carol = Employee(external_id="E2001", full_name="Carol Wisniewska", email="carol@example.com",
                     country="PL", department="Engineering", manager_external_id=None,
                     annual_leave_entitlement=30)
    session.add_all([alice, bob, carol])
    session.flush()
    yr = dt.date.today().year
    session.add_all([
        LeaveRecord(employee_id=alice.id, leave_type="annual",
                    start_date=dt.date(yr, 2, 10), end_date=dt.date(yr, 2, 14), days=5, status="approved"),
        LeaveRecord(employee_id=alice.id, leave_type="annual",
                    start_date=dt.date(yr, 7, 1), end_date=dt.date(yr, 7, 7), days=5, status="approved"),
        LeaveRecord(employee_id=bob.id, leave_type="annual",
                    start_date=dt.date(yr, 5, 5), end_date=dt.date(yr, 5, 9), days=5, status="approved"),
    ])
    session.commit()


def seed_documents(session: Session) -> None:
    for fname, locale, subject in _SEED_DOCS:
        raw = (SAMPLES / fname).read_text(encoding="utf-8")
        ingest_document(session, source_name=fname, raw_text=raw, version="v1",
                        locale=locale, subject_external_id=subject)


def init_db_and_seed() -> None:
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        seed_records(session)
        from app.services.vectorstore import get_vectorstore

        if get_vectorstore().count() == 0:
            seed_documents(session)
    finally:
        session.close()


if __name__ == "__main__":
    init_db_and_seed()
    print("seed complete")
