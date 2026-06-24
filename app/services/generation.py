"""Layer 4/6: build a grounded, citation-constrained prompt and generate.

The prompt forces the model to answer only from the numbered CONTEXT blocks
and to cite them as [n]; the fallback LLM honours the same contract.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.config import get_settings
from app.services.llm import (
    ChatMessage,
    ExtractiveFallbackLLM,
    chat_completion,
)
from app.services.model_router import endpoint_for, select_models, timeout_for
from app.services.vectorstore import ScoredChunk

_log = logging.getLogger("app")

_REFUSAL = re.compile(
    r"\b(i (don'?t|do not) know|i'?m not sure|cannot answer|can'?t answer|"
    r"not (in|covered (in|by)|found in) the (context|polic|approved)|"
    r"no (relevant )?information|contact hr|reach out to hr|nie wiem)\b",
    re.IGNORECASE,
)


def _looks_like_refusal(text: str) -> bool:
    t = (text or "").strip()
    return len(t) < 400 and bool(_REFUSAL.search(t))


# A model sometimes emits the refusal phrase and THEN keeps rambling with
# irrelevant context. Catch the refusal marker anywhere in the output (no length
# cap) so the whole answer is treated as a refusal and the ramble is discarded.
_REFUSAL_MARKER = re.compile(
    r"(i can only help with hr|"
    r"(could ?n.?t|can ?not|can.?t) find (information|anything|it|this|the answer)"
    r".{0,60}?(in (the )?(provided )?context|in the approved|in the (hr )?polic)|"
    r"mogę pomóc tylko w sprawach hr)",
    re.IGNORECASE,
)


def _is_refusal(text: str) -> bool:
    return _looks_like_refusal(text) or bool(_REFUSAL_MARKER.search(text or ""))


def _sanitize_citations(text: str, n_citations: int) -> str:
    """Remove inline [n] markers that reference a passage the model didn't
    actually receive (n outside 1..n_citations), and tidy leftover spacing."""
    if not text:
        return text

    def repl(m: re.Match) -> str:
        num = int(m.group(1))
        return m.group(0) if 1 <= num <= n_citations else ""

    out = re.sub(r"\[(\d+)\]", repl, text)
    out = re.sub(r"\s+([.,;:])", r"\1", out)   # " ." -> "."
    out = re.sub(r"[ \t]{2,}", " ", out)        # collapse double spaces
    return out.strip()


def _is_extractive_abstain(text: str) -> bool:
    """The extractive generator's two 'couldn't find anything' messages both
    begin this way; used to decide whether to escalate to a human."""
    return text.strip().lower().startswith("i could not find")

SYSTEM = {
    "en": (
        "You are the HR assistant for the company. Answer ONLY using the numbered "
        "context passages. Cite passages you use as [n]. Do NOT use any outside or "
        "general knowledge. If the question is not about HR, onboarding, or company "
        "policy, or the answer is not contained in the context, reply exactly: "
        "\"I can only help with HR and onboarding questions, and I couldn't find this "
        "in the approved policies. Please contact HR.\" Be concise."
    ),
    "pl": (
        "Jesteś asystentem HR firmy. Odpowiadaj WYŁĄCZNIE na podstawie ponumerowanych "
        "fragmentów kontekstu. Cytuj użyte fragmenty jako [n]. NIE korzystaj z wiedzy "
        "ogólnej. Jeśli pytanie nie dotyczy HR, wdrożenia lub polityki firmy, albo "
        "odpowiedzi nie ma w kontekście, odpowiedz dokładnie: \"Mogę pomóc tylko w "
        "sprawach HR i wdrożenia, a tego nie znalazłem w zatwierdzonych zasadach. "
        "Skontaktuj się z HR.\" Bądź zwięzły."
    ),
}


@dataclass
class GeneratedAnswer:
    text: str
    citations: list[dict]
    model: str = "extractive"
    tier: str = "none"


def _build_prompt(question: str, chunks: list[ScoredChunk], locale: str):
    context_lines, citations = [], []
    for i, ch in enumerate(chunks, start=1):
        context_lines.append(f"[{i}] {ch.text}")
        citations.append({
            "n": i,
            "section": ch.payload.get("section", ""),
            "source": ch.payload.get("source_bronze", ""),
            "version": ch.payload.get("version", ""),
            "score": round(ch.score, 3),
        })
    user = f"QUESTION: {question}\n\nCONTEXT:\n" + "\n".join(context_lines)
    messages = [
        ChatMessage("system", SYSTEM.get(locale, SYSTEM["en"])),
        ChatMessage("user", user),
    ]
    return messages, citations


_HR_HANDOFF = (
    "I couldn't find a confident answer to this in the approved HR policies, "
    "so I've routed it to an HR specialist who will follow up."
)


def generate_answer_events(question: str, chunks: list[ScoredChunk], locale: str = "en"):
    """Generator: yields ('attempt', model) before each try, then ('result', ...).

    Distinguishes a *refusal* (model replied "I don't know") from a *timeout*
    (model unavailable / errored / empty — a technical miss):

    Complex ("why"): Mistral first. Mistral refusal -> HR. Mistral timeout (even
      if online) -> Qwen. Qwen refusal -> HR. Qwen timeout/unavailable ->
      deterministic. A timeout NEVER escalates to HR for complex questions.
    Simple: Qwen -> (refusal) Mistral -> (refusal) HR. Any timeout -> deterministic.
    """
    from app.services.model_router import _is_available, is_complex

    settings = get_settings()
    messages, citations = _build_prompt(question, chunks, locale)
    fast, strong = settings.llm_model_fast, settings.llm_model_strong
    complex_q = settings.llm_router_enabled and is_complex(question, len(chunks))

    def _attempt(model: str):
        """Returns ('ok', text) | ('refusal', None) | ('timeout', None)."""
        base = endpoint_for(model)
        if not base:
            return ("timeout", None)
        try:
            text = chat_completion(
                base, settings.llm_api_key, model, messages,
                settings.llm_temperature, settings.llm_max_tokens, timeout_for(model),
            )
        except Exception as exc:  # noqa: BLE001 - timeout / transport / model error
            _log.warning("model %s failed (%s)", model, exc)
            return ("timeout", None)
        if not text.strip():
            _log.warning("model %s returned an empty response", model)
            return ("timeout", None)
        if _is_refusal(text):
            return ("refusal", None)
        return ("ok", text)

    def _tier(m: str) -> str:
        return "strong" if m == strong else "fast"

    def _deterministic():
        yield ("attempt", "extractive")
        return ExtractiveFallbackLLM().generate(
            messages, settings.llm_temperature, settings.llm_max_tokens
        )

    def _ok(model, text):
        clean = _sanitize_citations(text, len(citations))
        used = {int(m) for m in re.findall(r"\[(\d+)\]", clean)}
        cited = [c for c in citations if c["n"] in used] or citations
        return ("result", GeneratedAnswer(text=clean, citations=cited, model=model, tier=_tier(model)))

    def _hr():
        return ("result", GeneratedAnswer(text=_HR_HANDOFF, citations=[], model="escalated", tier="none"))

    if complex_q:
        for model in (strong, fast):          # Mistral first, then Qwen
            if not _is_available(model):
                continue                       # offline -> try the next model
            yield ("attempt", model)
            status, text = _attempt(model)
            if status == "ok":
                yield _ok(model, text)
                return
            if status == "refusal":
                yield _hr()                    # found no answer -> HR
                return
            # timeout -> fall through to the next model
        # all models offline or timed out -> deterministic (never HR on timeout)
        det = yield from _deterministic()
        yield ("result", GeneratedAnswer(text=det, citations=citations, model="extractive", tier="none"))
        return

    # ---- simple question ----
    # Qwen first, then Mistral. A refusal OR a timeout falls through to the next
    # model, so a Qwen timeout still tries Mistral before the deterministic step.
    # Terminal action depends on the LAST model actually tried:
    #   last refused -> HR ; last timed out (or no model online) -> deterministic.
    last_status = None
    for model in (fast, strong):
        if not _is_available(model):
            continue
        yield ("attempt", model)
        status, text = _attempt(model)
        last_status = status
        if status == "ok":
            yield _ok(model, text)
            return
        # refusal or timeout -> try the next model
    if last_status == "refusal":
        yield _hr()
    else:
        # timeout, or no model online -> deterministic
        det = yield from _deterministic()
        yield ("result", GeneratedAnswer(text=det, citations=citations, model="extractive", tier="none"))


def generate_answer(question: str, chunks: list[ScoredChunk], locale: str = "en") -> GeneratedAnswer:
    result: GeneratedAnswer | None = None
    for kind, payload in generate_answer_events(question, chunks, locale):
        if kind == "result":
            result = payload
    assert result is not None
    return result

    # No model answered (none configured, none available, or all failed/timed out).
    if plan.candidates and not settings.llm_fallback_on_error:
        raise RuntimeError("all candidate models failed and fallback is disabled")
    text = ExtractiveFallbackLLM().generate(
        messages, settings.llm_temperature, settings.llm_max_tokens
    )
    return GeneratedAnswer(text=text, citations=citations, model="extractive", tier="none")
