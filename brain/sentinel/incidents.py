"""Incident lifecycle: group qualifying findings into durable incidents."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from brain.sentinel.models import Finding, Incident, Severity
from brain.sentinel.store import SentinelStore

_OPEN_STATUSES = ("open", "investigating")


def _parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


class IncidentManager:
    def __init__(self, store: SentinelStore, threshold: Severity = Severity.HIGH,
                 group_seconds: int = 1800):
        self.store = store
        self.threshold = Severity.parse(threshold)
        self.group_seconds = group_seconds

    def _open_incident(self, category: str, now: datetime) -> dict | None:
        cutoff = now - timedelta(seconds=self.group_seconds)
        for row in self.store.incidents(limit=100):
            if row.get("category") != category or row.get("status") not in _OPEN_STATUSES:
                continue
            try:
                if _parse(row.get("updated_at") or row.get("created_at")) >= cutoff:
                    return row
            except ValueError:
                continue
        return None

    def handle(self, findings: list[Finding],
               now: datetime | None = None) -> list[Incident]:
        now = now or datetime.now(timezone.utc)
        eligible = [finding for finding in findings
                    if finding.severity.rank >= self.threshold.rank]
        if not eligible:
            return []
        groups: dict[str, list[Finding]] = defaultdict(list)
        for finding in eligible:
            groups[finding.category].append(finding)
        incidents = []
        for category, items in groups.items():
            severity = max((item.severity for item in items), key=lambda value: value.rank)
            existing = self._open_incident(category, now)
            if existing:
                incident = Incident.from_dict(existing)
                if severity.rank > incident.severity.rank:
                    incident.severity = severity
                for finding in items:
                    if finding.id not in incident.finding_ids:
                        incident.finding_ids.append(finding.id)
                    incident.add_timeline(
                        f"{finding.rule_id}: {finding.title} "
                        f"[{finding.severity.value} {finding.confidence:.0%}]",
                        now=now)
            else:
                incident = Incident(
                    title=f"{severity.value} {category} incident",
                    severity=severity, category=category,
                    summary=f"{len(items)} finding(s): " + "; ".join(
                        item.title for item in items[:3]),
                    finding_ids=[item.id for item in items])
                incident.add_timeline(
                    "Incident opened with evidence preserved from the current scan",
                    now=now)
                for finding in items:
                    incident.add_timeline(
                        f"{finding.rule_id}: {finding.title} "
                        f"[{finding.severity.value} {finding.confidence:.0%}]",
                        now=now)
            self.store.save_incident(incident)
            incidents.append(incident)
        return incidents
