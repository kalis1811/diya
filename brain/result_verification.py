"""Deterministic checks for tool outputs and planner-declared criteria."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import math
import re
from typing import Any

from brain.tool_registry import ToolError, ToolRegistry


class VerificationState(str, Enum):
    VERIFIED = "verified"
    PARTIALLY_VERIFIED = "partially_verified"
    UNVERIFIED = "unverified"
    FAILED = "failed"


@dataclass(frozen=True)
class VerificationResult:
    state: VerificationState
    evidence: tuple[str, ...]


class ResultVerifier:
    """Only supports a small allow-list of deterministic criteria."""
    CRITERIA = {"schema_valid", "non_empty", "has_sources", "has_citations",
                "dependencies_verified", "expected_output_match"}

    def __init__(self, registry: ToolRegistry):
        self.registry = registry

    def verify(self, tool_name: str, result: Any, criteria: tuple[str, ...],
               dependencies_verified: bool = True,
               expected_output: str = "") -> VerificationResult:
        evidence: list[str] = []
        try:
            self.registry.get(tool_name).validate_output(result)
            evidence.append("output_schema_valid")
        except (ToolError, KeyError):
            return VerificationResult(VerificationState.FAILED, ("output_schema_invalid",))
        passed = True
        for criterion in criteria:
            if criterion not in self.CRITERIA:
                passed = False
                continue
            okay = {
                "schema_valid": True,
                "non_empty": _non_empty(result),
                "has_sources": _contains_nonempty(result, "sources"),
                "has_citations": _contains_nonempty(result, "citations"),
                "dependencies_verified": dependencies_verified,
                "expected_output_match": _matches_expected(expected_output, result),
            }[criterion]
            if okay:
                evidence.append(criterion)
            else:
                passed = False
        if not set(criteria) & {"non_empty", "has_sources", "has_citations"}:
            passed = False
        if not criteria:
            passed = False
        state = VerificationState.VERIFIED if passed else VerificationState.PARTIALLY_VERIFIED
        return VerificationResult(state, tuple(evidence))


def _matches_expected(expected: str, result: Any) -> bool:
    ignored = {"that", "this", "with", "from", "into", "your", "their", "then",
               "after", "before", "should", "must", "will", "have", "been", "being",
               "task", "step", "valid", "verified"}
    expected_terms = {term for term in re.findall(r"[a-z0-9]{4,}", expected.casefold())
                      if term not in ignored}
    if not expected_terms:
        return False
    actual_text = json.dumps(result, ensure_ascii=False, sort_keys=True, default=str).casefold()
    actual_terms = set(re.findall(r"[a-z0-9]{4,}", actual_text))
    required = max(1, math.ceil(len(expected_terms) * 0.35))
    return len(expected_terms & actual_terms) >= required


def _non_empty(value: Any) -> bool:
    if value is None or value == "" or value == [] or value == {}:
        return False
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if (normalized in {"no result", "no supported action", "unavailable", "error"}
                or any(marker in normalized for marker in (
                    "couldn't reach", "could not reach", "needs a newsapi", "not configured",
                    "service is unavailable", "request failed", "returned an error"))):
            return False
    if isinstance(value, dict):
        return any(_non_empty(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_non_empty(item) for item in value)
    return True


def _contains_nonempty(value: Any, key: str) -> bool:
    if isinstance(value, dict):
        return any((name == key and _non_empty(item)) or _contains_nonempty(item, key)
                   for name, item in value.items())
    if isinstance(value, (list, tuple)):
        return any(_contains_nonempty(item, key) for item in value)
    return False
