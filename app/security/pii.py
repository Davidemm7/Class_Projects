"""Layer 9 (Security & Governance): PII detection / de-identification.

Used by the silver stage of the data pipeline so that personal data is
minimised before text is embedded into the searchable gold layer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE = re.compile(
    r"(?<![\d\-])(?:\+\d{1,3}[ ]?)?(?:\(?\d{2,4}\)?[ ]){2,3}\d{2,4}(?![\d\-])"
    r"|(?<!\d)\+\d{9,15}(?!\d)"
)
# Polish PESEL (11 digits) and generic national-id-like sequences
PESEL = re.compile(r"(?<!\d)\d{11}(?!\d)")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")


@dataclass
class Redaction:
    text: str
    count: int


def deidentify(text: str) -> Redaction:
    count = 0

    def _sub(pattern: re.Pattern, token: str, s: str) -> str:
        nonlocal count
        new, n = pattern.subn(token, s)
        count += n
        return new

    out = text
    out = _sub(EMAIL, "[EMAIL]", out)
    out = _sub(IBAN, "[IBAN]", out)
    out = _sub(PESEL, "[NATIONAL_ID]", out)
    out = _sub(PHONE, "[PHONE]", out)
    return Redaction(text=out, count=count)


def contains_pii(text: str) -> bool:
    return deidentify(text).count > 0
