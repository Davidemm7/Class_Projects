"""Layer 5/6: model-router agent (split-endpoint aware).

Decides, per request, which local model answers:
  * fast model (qwen2.5:1.5b) for simple lookups,
  * strong model (mistral:7b) for complex/multi-part questions.

Fast and strong models may live on SEPARATE endpoints/pods (ollama-fast,
ollama-strong). Each model is only used once its own endpoint reports it
available, so the UI can start answering with Qwen the moment it is online,
without waiting for Mistral to finish pulling. Candidates are tried in order;
if none are available the extractive generator is used.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass

from app.config import get_settings

_log = logging.getLogger("app")

# per-endpoint availability cache: base_url -> {"ts": float, "models": set|None}
# Short TTL so a model that just finished pulling is picked up within a few
# seconds rather than being treated as offline for a long window.
_CACHE: dict[str, dict] = {}
_TTL = 4.0

_COMPLEX = re.compile(
    r"\b(compare|comparison|difference|differ|versus|vs\.?|why|explain|reason|"
    r"calculate|step.?by.?step|pros and cons|trade.?offs?|summari[sz]e|"
    r"analy[sz]e|implications?|eligib|prorat)\b",
    re.IGNORECASE,
)


def endpoint_for(model: str) -> str | None:
    """The base URL that serves a given model (split endpoints, else the shared one)."""
    s = get_settings()
    if model == s.llm_model_strong and s.llm_base_url_strong:
        return s.llm_base_url_strong
    if model == s.llm_model_fast and s.llm_base_url_fast:
        return s.llm_base_url_fast
    return s.llm_base_url


def _available(base_url: str | None) -> set[str] | None:
    """Models present at an endpoint, or None if it can't be checked."""
    if not base_url:
        return None
    now = time.time()
    cached = _CACHE.get(base_url)
    if cached and now - cached["ts"] < _TTL:
        return cached["models"]
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    try:
        import httpx  # lazy

        resp = httpx.get(f"{root}/api/tags", timeout=2.0)
        resp.raise_for_status()
        names = {m.get("name", "") for m in resp.json().get("models", [])}
        names |= {n.split(":")[0] for n in names if n}
        _CACHE[base_url] = {"ts": now, "models": names}
        return names
    except Exception as exc:  # noqa: BLE001
        _log.debug("availability check failed for %s: %s", base_url, exc)
        _CACHE[base_url] = {"ts": now, "models": None}
        return None


def _is_available(model: str) -> bool:
    have = _available(endpoint_for(model))
    if have is None:
        return True  # unknown -> let the call try and fail over
    return model in have or model.split(":")[0] in have


@dataclass
class ModelPlan:
    candidates: list[str]
    tier: str
    reason: str


def is_complex(question: str, n_chunks: int) -> bool:
    score = 0
    if _COMPLEX.search(question):
        score += 2
    words = re.findall(r"\w+", question)
    if len(words) >= 28 or len(question) >= 180:
        score += 2
    if question.count("?") >= 2:
        score += 1
    if n_chunks >= 5:
        score += 1
    return score >= 2


def select_models(question: str, n_chunks: int) -> ModelPlan:
    s = get_settings()
    if not (s.llm_base_url or s.llm_base_url_fast or s.llm_base_url_strong):
        return ModelPlan([], "none", "no model endpoint configured")

    fast, strong = s.llm_model_fast, s.llm_model_strong
    if not s.llm_router_enabled:
        order = [s.llm_model or fast]
        tier, reason = "fast", "router disabled"
    else:
        complex_q = is_complex(question, n_chunks)
        order = [strong, fast] if complex_q else [fast, strong]
        tier = "strong" if complex_q else "fast"
        reason = "complex question" if complex_q else "simple question"

    candidates = [m for m in order if _is_available(m)]
    if not candidates:
        return ModelPlan([], "none", f"{reason}; preferred model(s) not online yet")
    if candidates[0] == fast:
        tier = "fast"
    return ModelPlan(candidates, tier, reason)


def timeout_for(model: str) -> float:
    s = get_settings()
    return s.llm_strong_timeout_seconds if model == s.llm_model_strong else s.llm_timeout_seconds


def any_model_available() -> bool:
    """True only if a fast/strong model is actually present at its endpoint.

    Used to decide whether the LLM should handle low-confidence / greeting style
    questions instead of the deterministic extractive fallback. Strict: an
    unreachable or still-pulling endpoint counts as not available.
    """
    s = get_settings()
    if not (s.llm_base_url or s.llm_base_url_fast or s.llm_base_url_strong):
        return False
    for m in (s.llm_model_fast, s.llm_model_strong):
        have = _available(endpoint_for(m))
        if have and (m in have or m.split(":")[0] in have):
            return True
    return False
