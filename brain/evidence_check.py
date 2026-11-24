"""Conservative lexical coverage checks between answer statements and sources.

This check can find claims that have little wording overlap with retrieved
evidence. It is not a semantic entailment model and must never label an answer
as factually verified.
"""
from __future__ import annotations

import math
import re
from typing import Any

_WORD_RE = re.compile(r"[\w]+", re.UNICODE)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_CHECK_NOTE_RE = re.compile(
    r"\n\n\*\*Evidence check:\*\*.*\Z", re.IGNORECASE | re.DOTALL)
_NUMBER_ONLY_RE = re.compile(r"^[\s(+\-−]*\d[\d,./:%+\-−\s)]*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|>\s*)")
_STOP_WORDS = frozenset("""
 a about above after again against all am an and any are as at be because been
 before being below between both but by can could did do does doing down during
 each few for from further had has have having he her here hers herself him
 himself his how i if in into is it its itself just me more most my myself no
 nor of off on once only or other our ours ourselves out over own same she
 should so some such than that the their theirs them themselves then there
 these they this those through to too under until up very was we were what
 when where which while who whom why will with you your yours yourself yourselves
""".split())


def _content_tokens(text: str) -> set[str]:
    return {word.casefold() for word in _WORD_RE.findall(text)
            if word.casefold() not in _STOP_WORDS and len(word) > 1}


def _claims(answer: str) -> list[str]:
    answer = _CHECK_NOTE_RE.sub("", answer)
    answer = _CODE_BLOCK_RE.sub(" ", answer)
    claims = []
    for part in _SENTENCE_RE.split(answer):
        claim = _BULLET_RE.sub("", part).strip(" \t\r\n#*_`>")
        if not claim or claim.startswith("[") or claim.casefold() in {"sources:", "sources"}:
            continue
        if (len(_content_tokens(claim)) >= 2
                or _NUMBER_ONLY_RE.fullmatch(claim)):
            claims.append(claim)
    return claims[:40]


def check_answer_evidence(answer: str, sources: list[dict[str, Any]] | None) -> dict | None:
    """Report wording coverage for answer statements against provided excerpts.

    A return of ``None`` means no source evidence was supplied. ``matched``
    means wording overlap passed a heuristic threshold; it does not mean the
    source entails or proves the statement.
    """
    valid_sources = [source for source in (sources or [])
                     if isinstance(source, dict)
                     and isinstance(source.get("snippet"), str)
                     and source["snippet"].strip()
                     and not source["snippet"].strip().startswith(("https://", "http://"))
                     and _content_tokens(source["snippet"])]
    if not valid_sources:
        return None

    claims = _claims(answer)
    if not claims:
        return {
            "method": "lexical_overlap_v1",
            "assessment": "lexical_overlap_only_not_entailment",
            "status": "no_claims",
            "claims_checked": 0,
            "claims_matched": 0,
            "claims_unmatched": 0,
            "match_ratio": None,
            "unmatched_claims": [],
        }

    source_tokens = _content_tokens(" ".join(str(s["snippet"]) for s in valid_sources))
    matched = []
    unmatched = []
    for claim in claims:
        tokens = _content_tokens(claim)
        overlap = tokens & source_tokens
        minimum = len(tokens) if len(tokens) <= 3 else max(3, math.ceil(len(tokens) * 0.55))
        (matched if len(overlap) >= minimum else unmatched).append(claim)

    checked = len(claims)
    matched_count = len(matched)
    ratio = matched_count / checked
    status = ("matched" if not unmatched else
              "partial" if matched_count else "unmatched")
    return {
        "method": "lexical_overlap_v1",
        "assessment": "lexical_overlap_only_not_entailment",
        "status": status,
        "claims_checked": checked,
        "claims_matched": matched_count,
        "claims_unmatched": len(unmatched),
        "match_ratio": round(ratio, 3),
        "unmatched_claims": [claim[:280] for claim in unmatched[:8]],
    }


def evidence_warning(report: dict | None) -> str:
    """Format a cautious user-facing note for claims with weak source overlap."""
    if not report or not report.get("unmatched_claims"):
        return ""
    return ("\n\n**Evidence check:** Some statements could not be matched to retrieved "
            "excerpts, so they are unverified by those sources; lexical checks can miss "
            "accurate paraphrases.")


def apply_evidence_check(answer: str, sources: list[dict[str, Any]] | None
                         ) -> tuple[str, dict | None]:
    """Return an answer with a clear caution when source wording does not match."""
    report = check_answer_evidence(answer, sources)
    warning = evidence_warning(report)
    if warning and warning not in answer:
        answer = answer.rstrip() + warning
    return answer, report
