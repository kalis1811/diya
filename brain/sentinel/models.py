"""Validated security findings and incidents.

A finding is evidence-backed observation produced by deterministic detectors.
`verified` separates confirmed indicators from model or heuristic hypotheses;
nothing here may promote a suspicion to a confirmed compromise on its own.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

CATEGORIES = ("process", "network", "logon", "file", "persistence", "system")
PROTECTION_LEVELS = ("guardian", "active_defense", "incident_response")
FINDING_STATUSES = ("new", "investigating", "resolved", "dismissed", "false_positive")
INCIDENT_STATUSES = ("open", "investigating", "contained", "resolved")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Severity(str, Enum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

    @property
    def rank(self) -> int:
        return list(Severity).index(self)

    @classmethod
    def parse(cls, value: "Severity | str") -> "Severity":
        if isinstance(value, Severity):
            return value
        try:
            return cls(str(value).strip().upper())
        except ValueError as exc:
            raise ValueError(f"Unknown severity: {value!r}") from exc


@dataclass(frozen=True)
class Finding:
    rule_id: str
    category: str
    severity: Severity
    confidence: float
    title: str
    subject: str
    evidence: dict
    recommendation: str
    verified: bool = False
    status: str = "new"
    id: str = field(default_factory=lambda: uuid4().hex)
    created_at: str = field(default_factory=_now_iso)

    def __post_init__(self) -> None:
        for name in ("rule_id", "title", "subject"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"Finding {name} must not be blank")
        if self.category not in CATEGORIES:
            raise ValueError(f"Finding category must be one of {CATEGORIES}")
        object.__setattr__(self, "severity", Severity.parse(self.severity))
        if not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("Finding confidence must be between 0 and 1")
        if self.status not in FINDING_STATUSES:
            raise ValueError(f"Finding status must be one of {FINDING_STATUSES}")
        if not isinstance(self.evidence, dict):
            raise ValueError("Finding evidence must be a dict")
        try:
            json.dumps(self.evidence)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Finding evidence must be JSON-serializable: {exc}") from exc

    @property
    def dedupe_key(self) -> str:
        return f"{self.rule_id.strip().casefold()}:{self.subject.strip().casefold()}"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "rule_id": self.rule_id,
            "category": self.category,
            "severity": self.severity.value,
            "confidence": self.confidence,
            "title": self.title,
            "subject": self.subject,
            "evidence": self.evidence,
            "recommendation": self.recommendation,
            "verified": self.verified,
            "status": self.status,
            "dedupe_key": self.dedupe_key,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Finding":
        return cls(
            rule_id=data["rule_id"], category=data["category"],
            severity=data["severity"], confidence=float(data["confidence"]),
            title=data["title"], subject=data["subject"],
            evidence=data.get("evidence") or {},
            recommendation=data.get("recommendation", ""),
            verified=bool(data.get("verified", False)),
            status=data.get("status", "new"), id=data["id"],
            created_at=data["created_at"])


@dataclass
class Incident:
    title: str
    severity: Severity
    summary: str = ""
    category: str = ""
    finding_ids: list[str] = field(default_factory=list)
    timeline: list[dict] = field(default_factory=list)
    status: str = "open"
    id: str = field(default_factory=lambda: uuid4().hex)
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("Incident title must not be blank")
        self.severity = Severity.parse(self.severity)
        if self.status not in INCIDENT_STATUSES:
            raise ValueError(f"Incident status must be one of {INCIDENT_STATUSES}")
        if self.category and self.category not in CATEGORIES:
            raise ValueError(f"Incident category must be empty or one of {CATEGORIES}")

    def add_timeline(self, message: str, *, now: datetime | None = None) -> dict:
        if not message.strip():
            raise ValueError("Timeline message must not be blank")
        stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        entry = {"timestamp": stamp, "message": message.strip()}
        self.timeline.append(entry)
        self.updated_at = stamp
        return entry

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "severity": self.severity.value,
            "summary": self.summary,
            "category": self.category,
            "finding_ids": list(self.finding_ids),
            "timeline": [dict(entry) for entry in self.timeline],
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Incident":
        return cls(
            title=data["title"], severity=data["severity"],
            summary=data.get("summary", ""),
            category=data.get("category", ""),
            finding_ids=list(data.get("finding_ids") or []),
            timeline=[dict(entry) for entry in data.get("timeline") or []],
            status=data.get("status", "open"), id=data["id"],
            created_at=data["created_at"],
            updated_at=data.get("updated_at", data["created_at"]))
