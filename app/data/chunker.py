"""Layer 7 (Data): split documents into retrieval chunks, preserving the
section heading each chunk came from (used as lineage 'section')."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Chunk:
    text: str
    section: str
    ordinal: int


def chunk_markdown(text: str, target_chars: int = 700, overlap: int = 120) -> list[Chunk]:
    sections: list[tuple[str, str]] = []
    current_heading = "Introduction"
    buffer: list[str] = []
    for line in text.splitlines():
        h = re.match(r"^#{1,6}\s+(.*)$", line.strip())
        if h:
            if buffer:
                sections.append((current_heading, "\n".join(buffer).strip()))
                buffer = []
            current_heading = h.group(1).strip()
        else:
            buffer.append(line)
    if buffer:
        sections.append((current_heading, "\n".join(buffer).strip()))

    chunks: list[Chunk] = []
    ordinal = 0
    for heading, body in sections:
        body = re.sub(r"\n{3,}", "\n\n", body).strip()
        if not body:
            continue
        start = 0
        n = len(body)
        while start < n:
            end = min(start + target_chars, n)
            piece = body[start:end]
            # try not to cut mid-sentence (only when more text remains)
            if end < n:
                cut = piece.rfind(". ")
                if cut > target_chars * 0.5:
                    piece = piece[: cut + 1]
                    end = start + len(piece)
            chunks.append(Chunk(text=piece.strip(), section=heading, ordinal=ordinal))
            ordinal += 1
            if end >= n:
                break
            start = max(end - overlap, start + 1)
    return chunks
