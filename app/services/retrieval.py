"""Layer 4/7: retrieval service — embed the query and search the gold index."""
from __future__ import annotations

from dataclasses import dataclass

from app.config import get_settings
from app.services.embeddings import get_embedder
from app.services.vectorstore import ScoredChunk, get_vectorstore


@dataclass
class RetrievalResult:
    chunks: list[ScoredChunk]
    top_score: float


def retrieve(query: str, locale: str | None = None, top_k: int | None = None) -> RetrievalResult:
    settings = get_settings()
    embedder = get_embedder()
    store = get_vectorstore()
    qvec = embedder.embed([query])[0]
    chunks = store.search(qvec, top_k or settings.retrieval_top_k, locale=locale)
    top = chunks[0].score if chunks else 0.0
    return RetrievalResult(chunks=chunks, top_score=top)
