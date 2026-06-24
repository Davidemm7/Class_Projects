"""Layer 6 (Foundation Model): multilingual text embeddings.

Backends (selected by SHH_EMBEDDINGS_BACKEND):
  * fastembed: real ONNX embeddings (e.g. BAAI/bge-small-en-v1.5) — light, no
    torch. Best scope separation for the confidence gate.
  * bge: BAAI/bge-m3 via sentence-transformers (heavier, bilingual EN/PL).
  * hashing: deterministic offline fallback (no model download, crude scores).
Each backend exposes a `recommended_threshold` so the confidence gate stays
calibrated even if it falls back. All return L2-normalised float vectors.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from functools import lru_cache

from app.config import get_settings

_log = logging.getLogger("app")
_TOKEN = re.compile(r"\w+", re.UNICODE)


def _l2(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class HashingEmbeddings:
    """Hashed character/word n-gram embeddings. Deterministic and offline."""

    recommended_threshold = 0.28

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def _tokens(self, text: str) -> list[str]:
        words = [w.lower() for w in _TOKEN.findall(text)]
        grams = words[:]
        for i in range(len(words) - 1):
            grams.append(words[i] + "_" + words[i + 1])
        for w in words:
            for i in range(len(w) - 2):
                grams.append("#" + w[i : i + 3])
        return grams

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            for tok in self._tokens(text):
                h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest(), "big")
                idx = h % self.dim
                sign = 1.0 if (h >> 63) & 1 else -1.0
                vec[idx] += sign
            out.append(_l2(vec))
        return out


class FastEmbedEmbeddings:
    """Real ONNX embeddings via fastembed (lazy import, no torch)."""

    recommended_threshold = 0.55  # bge-small cosine sims; tune on real data

    def __init__(self, model_name: str) -> None:
        from fastembed import TextEmbedding  # lazy

        self._model = TextEmbedding(model_name=model_name)
        probe = next(iter(self._model.embed(["dimension probe"])))
        self.dim = len(probe)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_l2([float(x) for x in v]) for v in self._model.embed(list(texts))]


class BGEEmbeddings:
    """BAAI/bge-m3 via sentence-transformers (lazy import)."""

    recommended_threshold = 0.45

    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer  # lazy

        self._model = SentenceTransformer(model_name)
        self.dim = self._model.get_sentence_embedding_dimension()

    def embed(self, texts: list[str]) -> list[list[float]]:
        vecs = self._model.encode(texts, normalize_embeddings=True)
        return [list(map(float, v)) for v in vecs]


@lru_cache
def get_embedder():
    settings = get_settings()
    backend = settings.embeddings_backend
    if backend == "fastembed":
        try:
            emb = FastEmbedEmbeddings(settings.embeddings_model)
            _log.info("embeddings backend=fastembed model=%s dim=%s", settings.embeddings_model, emb.dim)
            return emb
        except Exception as exc:  # noqa: BLE001
            _log.warning("fastembed unavailable (%s); falling back to hashing", exc)
    elif backend == "bge":
        try:
            emb = BGEEmbeddings(settings.embeddings_model)
            _log.info("embeddings backend=bge model=%s dim=%s", settings.embeddings_model, emb.dim)
            return emb
        except Exception as exc:  # noqa: BLE001
            _log.warning("bge/sentence-transformers unavailable (%s); falling back to hashing", exc)
    _log.info("embeddings backend=hashing dim=%s", settings.embed_dim_hashing)
    return HashingEmbeddings(settings.embed_dim_hashing)


def confidence_threshold() -> float:
    """Effective gate threshold: explicit setting if given, else the active
    backend's recommended value (so a fallback can't over-block)."""
    settings = get_settings()
    if settings.confidence_threshold is not None:
        return settings.confidence_threshold
    return getattr(get_embedder(), "recommended_threshold", 0.28)
