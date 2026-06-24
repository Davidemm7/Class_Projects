"""Layer 6 (Foundation Model): chat generation.

Primary backend: an OpenAI-compatible endpoint (vLLM serving Mistral/Qwen).
Fallback: a deterministic, *extractive* generator that composes a grounded
answer from the retrieved context. This keeps the RAG contract (grounded +
cited, never invents) intact even with no model server available.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from app.config import get_settings


@dataclass
class ChatMessage:
    role: str
    content: str


def chat_completion(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[ChatMessage],
    temperature: float,
    max_tokens: int,
    timeout: float,
) -> str:
    """One OpenAI-compatible chat call against a specific model."""
    import httpx  # lazy

    resp = httpx.post(
        f"{base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "messages": [m.__dict__ for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    msg = (data.get("choices") or [{}])[0].get("message", {}) or {}
    return (msg.get("content") or "").strip()


class VLLMClient:
    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def generate(self, messages: list[ChatMessage], temperature: float, max_tokens: int) -> str:
        return chat_completion(
            self.base_url, self.api_key, self.model, messages,
            temperature, max_tokens, get_settings().llm_timeout_seconds,
        )


class ExtractiveFallbackLLM:
    """Builds a grounded answer from CONTEXT blocks in the user prompt.

    It never introduces facts that are absent from the context; if no context
    is present it returns an explicit 'I don't know' style answer, mirroring
    the behaviour we require from the real model.
    """

    _ctx = re.compile(r"\[(\d+)\]\s*(.*?)(?=\n\[\d+\]|\Z)", re.DOTALL)

    def generate(self, messages: list[ChatMessage], temperature: float, max_tokens: int) -> str:
        user = next((m.content for m in reversed(messages) if m.role == "user"), "")
        question = ""
        qm = re.search(r"QUESTION:\s*(.*)", user)
        if qm:
            question = qm.group(1).strip()
        context_part = user.split("CONTEXT:", 1)[-1]
        blocks = self._ctx.findall(context_part)
        if not blocks:
            return (
                "I could not find this in the approved HR knowledge base, so I will not guess. "
                "Please rephrase or ask HR directly."
            )
        # Rank context sentences by lexical overlap with the question.
        q_terms = {w.lower() for w in re.findall(r"\w+", question)}
        best: list[tuple[int, str, float]] = []
        for idx, body in blocks:
            for sent in re.split(r"(?<=[.!?])\s+", body.strip()):
                sent = sent.strip()
                terms = {w.lower() for w in re.findall(r"\w+", sent)}
                if len(sent) < 12 or not terms:
                    continue
                score = len(q_terms & terms) / (len(terms) ** 0.5)
                best.append((int(idx), sent, score))
        best.sort(key=lambda x: x[2], reverse=True)
        # Relevance floor: if nothing overlaps the question meaningfully, abstain.
        if not best or best[0][2] < 0.35:
            return (
                "I could not find a confident answer in the approved HR knowledge base, "
                "so I won't guess. Please rephrase or contact HR."
            )
        # Keep the top distinct sentences (dedupe near-identical text from overlapping chunks).
        chosen: list[tuple[int, str]] = []
        seen: set[str] = set()
        for idx, sent, score in best:
            if score <= 0:
                continue
            norm = re.sub(r"\W+", " ", sent.lower()).strip()
            if norm in seen:
                continue
            seen.add(norm)
            chosen.append((idx, sent))
            if len(chosen) == 3:
                break
        used_sources = sorted({c[0] for c in chosen})
        answer = " ".join(c[1] for c in chosen)
        cites = "".join(f"[{i}]" for i in used_sources)
        return f"{answer} {cites}".strip()


@lru_cache
def get_llm():
    settings = get_settings()
    if settings.llm_base_url:
        return VLLMClient(settings.llm_base_url, settings.llm_api_key, settings.llm_model)
    return ExtractiveFallbackLLM()
