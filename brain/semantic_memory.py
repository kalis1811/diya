"""Opt-in semantic ranking over explicitly saved memories."""
from __future__ import annotations

from dataclasses import dataclass
from math import sqrt
from typing import Callable


@dataclass(frozen=True)
class MemoryMatch:
    memory: dict
    relevance: float
    confidence: str
    provenance: str


class SemanticMemoryRetriever:
    """Embeds query and saved records at retrieval time; never saves conversations."""
    def __init__(self, embed: Callable[[str], list[float]]):
        self.embed = embed

    def retrieve(self, query: str, records: list[dict], limit: int = 8) -> list[MemoryMatch]:
        query_vector = self.embed(query)
        ranked = []
        for position, record in enumerate(records):
            text = record.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            vector = self.embed(text)
            score = _cosine(query_vector, vector)
            if score <= 0:
                continue
            confidence = "high" if score >= 0.75 else "medium" if score >= 0.5 else "low"
            provenance = record.get("source") or record.get("created_at") or "user-saved memory"
            ranked.append((score, -position, MemoryMatch(record, score, confidence, provenance)))
        ranked.sort(reverse=True, key=lambda item: (item[0], item[1]))
        return [item[2] for item in ranked[:max(0, limit)]]

    @staticmethod
    def summarize(records: list[dict], max_items: int = 5) -> str:
        """Produce a display-only summary; does not update or merge saved memories."""
        return "\n".join(f"- {record['text']}" for record in records[:max_items]
                         if isinstance(record.get("text"), str))


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("embedding vectors must be non-empty and have equal dimensions")
    denominator = sqrt(sum(x * x for x in left) * sum(y * y for y in right))
    return sum(x * y for x, y in zip(left, right)) / denominator if denominator else 0.0
