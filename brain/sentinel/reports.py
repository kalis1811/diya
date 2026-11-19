"""Deterministic daily security reports built from stored Sentinel findings.

No model calls: every number here comes from the local event and incident
files so a report can be trusted even when Diya's LLM is offline.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from brain.sentinel.models import Severity
from brain.sentinel.store import SentinelStore


def _parse_day(day: str | date | None, now: datetime) -> date:
    if day is None:
        return now.astimezone(timezone.utc).date()
    if isinstance(day, datetime):
        return day.astimezone(timezone.utc).date()
    if isinstance(day, date):
        return day
    try:
        return date.fromisoformat(str(day))
    except ValueError as exc:
        raise ValueError(f"day must be an ISO date (YYYY-MM-DD): {day}") from exc


def build_daily_report(store: SentinelStore, *, day: str | date | None = None,
                       now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    chosen = _parse_day(day, now)
    start = datetime(chosen.year, chosen.month, chosen.day, tzinfo=timezone.utc)
    end = start + timedelta(days=1)

    rows = store.events_between(start, end)
    by_severity: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for row in rows:
        level = str(row.get("severity") or "INFO")
        by_severity[level] = by_severity.get(level, 0) + 1
        category = str(row.get("category") or "unknown")
        by_category[category] = by_category.get(category, 0) + 1

    ranked = sorted(rows, key=lambda row: (
        Severity.parse(row.get("severity") or "INFO").rank,
        str(row.get("created_at", ""))), reverse=True)

    incidents = []
    open_count = 0
    for incident in store.incidents(limit=200):
        if incident.get("status") in {"open", "investigating"}:
            open_count += 1
        try:
            created = datetime.fromisoformat(str(incident["created_at"]))
        except (KeyError, ValueError):
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if start <= created < end:
            incidents.append(incident)

    return {
        "day": chosen.isoformat(),
        "generated_at": now.isoformat(timespec="seconds"),
        "total_findings": len(rows),
        "events_by_severity": by_severity,
        "events_by_category": by_category,
        "unverified_findings": sum(1 for row in rows if not row.get("verified")),
        "open_incidents": open_count,
        "incidents": incidents,
        "top_findings": ranked[:10],
    }


def report_markdown(report: dict) -> str:
    lines = [f"# Diya Sentinel security report - {report['day']}", ""]
    counts = ", ".join(f"{level} {count}" for level, count
                       in sorted(report["events_by_severity"].items(),
                                 key=lambda item: Severity.parse(item[0]).rank,
                                 reverse=True))
    lines.append(f"Findings today: {report['total_findings']}"
                 + (f" ({counts})" if counts else ""))
    lines.append(f"Open incidents: {report['open_incidents']}")
    if report["unverified_findings"]:
        lines.append(f"Unverified hypotheses: {report['unverified_findings']}")
    lines.append("")

    if report["incidents"]:
        lines.append("## Incidents")
        for incident in report["incidents"]:
            lines.append(f"- {incident.get('created_at', '')} "
                         f"{incident.get('severity', '')} "
                         f"{incident.get('title', 'incident')} "
                         f"[{incident.get('status', 'open')}]")
        lines.append("")

    if report["top_findings"]:
        lines.append("## Top findings")
        for finding in report["top_findings"]:
            verified = "verified" if finding.get("verified") else "unverified"
            lines.append(f"- {finding.get('severity', 'INFO')} "
                         f"{finding.get('rule_id', '')}: "
                         f"{finding.get('title', '')} ({verified})")
        lines.append("")

    if not report["total_findings"] and not report["incidents"]:
        lines.append("No findings or incidents were recorded for this day.")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
