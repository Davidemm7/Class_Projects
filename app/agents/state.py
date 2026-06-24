"""Layer 5 (AI Agent): the shared state object passed between agents."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentState:
    question: str
    trace_id: str
    locale: str = "en"
    route: str = ""              # records | policy | sensitive
    decision: str = "answered"   # answered | escalated
    validation: str = "skipped"  # skipped | passed | failed:<reason>
    model: str = ""              # which LLM answered (or "extractive")
    answer: str = ""
    citations: list[dict] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    confidence: float = 0.0
    escalation_reason: str = ""
    record_data: dict[str, Any] = field(default_factory=dict)
    retrieved: list[Any] = field(default_factory=list, repr=False)  # ScoredChunk carryover
