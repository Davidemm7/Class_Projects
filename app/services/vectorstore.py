"""Layer 8 (Integration) + Layer 7 (Data): the gold vector index.

Primary backend: Qdrant. Fallback: an in-memory cosine index so retrieval
works with no Qdrant container. Same interface either way.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache
from threading import RLock

from app.config import get_settings


@dataclass
class ScoredChunk:
    chunk_id: str
    text: str
    score: float
    payload: dict


@dataclass
class _Point:
    chunk_id: str
    vector: list[float]
    text: str
    payload: dict = field(default_factory=dict)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class InMemoryVectorStore:
    def __init__(self) -> None:
        self._points: dict[str, _Point] = {}
        self._lock = RLock()

    def upsert(self, points: list[_Point]) -> None:
        with self._lock:
            for p in points:
                self._points[p.chunk_id] = p

    def search(self, vector: list[float], top_k: int, locale: str | None = None) -> list[ScoredChunk]:
        with self._lock:
            cands = self._points.values()
            if locale:
                cands = [p for p in cands if p.payload.get("locale") in (locale, None)]
            scored = [
                ScoredChunk(p.chunk_id, p.text, _cosine(vector, p.vector), p.payload)
                for p in cands
            ]
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]

    def delete(self, chunk_ids: list[str]) -> int:
        with self._lock:
            n = 0
            for cid in chunk_ids:
                if self._points.pop(cid, None) is not None:
                    n += 1
            return n

    def count(self) -> int:
        return len(self._points)


class QdrantVectorStore:
    def __init__(self, url: str, collection: str, dim: int) -> None:
        from qdrant_client import QdrantClient  # lazy
        from qdrant_client.http import models as qm

        self._qm = qm
        self.collection = collection
        self.client = QdrantClient(url=url)
        existing = {c.name for c in self.client.get_collections().collections}
        if collection not in existing:
            self.client.create_collection(
                collection_name=collection,
                vectors_config=qm.VectorParams(size=dim, distance=qm.Distance.COSINE),
            )

    def upsert(self, points: list[_Point]) -> None:
        qm = self._qm
        self.client.upsert(
            collection_name=self.collection,
            points=[
                qm.PointStruct(id=abs(hash(p.chunk_id)) % (2**63), vector=p.vector,
                               payload={"chunk_id": p.chunk_id, "text": p.text, **p.payload})
                for p in points
            ],
        )

    def search(self, vector: list[float], top_k: int, locale: str | None = None) -> list[ScoredChunk]:
        qm = self._qm
        flt = None
        if locale:
            flt = qm.Filter(should=[
                qm.FieldCondition(key="locale", match=qm.MatchValue(value=locale)),
            ])
        hits = self.client.search(self.collection, query_vector=vector, limit=top_k, query_filter=flt)
        return [
            ScoredChunk(h.payload["chunk_id"], h.payload["text"], float(h.score), h.payload)
            for h in hits
        ]

    def delete(self, chunk_ids: list[str]) -> int:
        qm = self._qm
        self.client.delete(
            self.collection,
            points_selector=qm.FilterSelector(filter=qm.Filter(should=[
                qm.FieldCondition(key="chunk_id", match=qm.MatchValue(value=cid)) for cid in chunk_ids
            ])),
        )
        return len(chunk_ids)

    def count(self) -> int:
        return self.client.count(self.collection).count


@lru_cache
def get_vectorstore():
    settings = get_settings()
    if settings.qdrant_url:
        try:
            return QdrantVectorStore(settings.qdrant_url, settings.qdrant_collection, settings.embed_dim)
        except Exception:  # pragma: no cover - depends on running Qdrant
            pass
    return InMemoryVectorStore()


def make_point(chunk_id: str, vector: list[float], text: str, payload: dict) -> _Point:
    return _Point(chunk_id=chunk_id, vector=vector, text=text, payload=payload)
