"""Read-only Sentinel tools for Diya's bounded tool-using assistant.

Every tool here only reads stored findings, live process and network snapshots,
or deterministic summaries. None of them can change the protection level,
approve an action, or touch the system: those stay behind the owner-only
Sentinel endpoints so a model can explain but never act on its own.
"""
from __future__ import annotations

import re

from brain.sentinel.monitoring.network_monitor import is_public_address
from brain.sentinel.reports import build_daily_report, report_markdown
from brain.tool_registry import ToolDefinition, ToolPermission, ToolRegistry

MAX_ROWS = 25

SEVERITY_ORDER = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")

_FINDING_FIELDS = ("id", "created_at", "severity", "category", "rule_id", "title",
                   "subject", "confidence", "verified", "status")
_INCIDENT_FIELDS = ("id", "created_at", "updated_at", "title", "severity",
                    "status", "summary")
_ACTION_FIELDS = ("id", "created_at", "updated_at", "kind", "target", "reason",
                  "status")


def _limit(value, default: int, maximum: int = MAX_ROWS) -> int:
    try:
        number = int(value) if value is not None else default
    except (TypeError, ValueError):
        number = default
    return max(1, min(number, maximum))


def _pick(row: dict, fields: tuple[str, ...]) -> dict:
    return {key: row.get(key) for key in fields}


def status_summary(engine) -> dict:
    events = engine.store.events(limit=1000)
    by_severity: dict[str, int] = {}
    for event in events:
        level = str(event.get("severity") or "INFO")
        by_severity[level] = by_severity.get(level, 0) + 1
    open_incidents = [row for row in engine.store.incidents(limit=200)
                      if row.get("status") in {"open", "investigating"}]
    return {
        "enabled": engine.enabled,
        "protection_level": engine.protection_level,
        "automation": "active" if engine.automation_active else "stopped",
        "threat_count": len(events),
        "events_by_severity": by_severity,
        "open_incidents": len(open_incidents),
        "unread_notifications": engine.store.unread_notification_count(),
        "last_scan": engine.last_scan,
        "scan_running": engine.scan_running,
    }


def recent_findings(engine, limit=20, min_severity=None) -> dict:
    rows = engine.store.events(limit=_limit(limit, 20, 100),
                               min_severity=min_severity)
    return {"count": len(rows), "findings": [_pick(row, _FINDING_FIELDS)
                                            for row in rows]}


def open_incidents(engine, limit=10) -> dict:
    rows = engine.store.incidents(limit=_limit(limit, 10, 50))
    return {"count": len(rows), "incidents": [_pick(row, _INCIDENT_FIELDS)
                                             for row in rows]}


def public_connections(engine) -> dict:
    rows = [conn for conn in engine.network_monitor.snapshot()
            if conn.status == "ESTABLISHED"
            and is_public_address(conn.remote_address)]
    rows.sort(key=lambda conn: (conn.process.casefold(), conn.remote_address))
    return {
        "count": len(rows),
        "truncated": len(rows) > MAX_ROWS,
        "connections": [{
            "process": conn.process, "pid": conn.pid,
            "local": f"{conn.local_address}:{conn.local_port}",
            "remote_address": conn.remote_address,
            "remote_port": conn.remote_port,
        } for conn in rows[:MAX_ROWS]],
    }


def daily_report(engine, day=None) -> dict:
    report = build_daily_report(engine.store, day=day)
    return {"report": report, "markdown": report_markdown(report)}


def pending_actions(engine, status=None) -> dict:
    rows = engine.store.actions(limit=20, status=status or None)
    return {"count": len(rows), "actions": [_pick(row, _ACTION_FIELDS)
                                           for row in rows]}


def run_scan(engine) -> dict:
    result = engine.scan_once()
    if result.get("status") != "ok":
        return {"status": result.get("status", "error")}
    return {
        "status": "ok",
        "scanned_at": result["scanned_at"],
        "baseline": result["baseline"],
        "automation": result["automation"],
        "suppressed": result["suppressed"],
        "findings": [_pick(row, _FINDING_FIELDS) for row in result["findings"]],
        "incidents": result["incidents"],
        "sources": result["sources"],
    }


def _scan_time_text(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    stamp = text[:19].replace("T", " ")
    return f"{stamp} UTC" if text.endswith(("Z", "+00:00")) else stamp


def brief(engine) -> str:
    """Deterministic owner-facing summary used when the model is unavailable."""
    status = status_summary(engine)
    state = "on" if status["enabled"] else "off"
    counts = status["events_by_severity"]
    severity_text = ", ".join(
        f"{level} {counts[level]}" for level in SEVERITY_ORDER if counts.get(level))
    findings_line = f"Recorded findings: {status['threat_count']}"
    if severity_text:
        findings_line += f" ({severity_text})"
    lines = [
        f"Sentinel monitoring is {state} at the {status['protection_level']} "
        f"level; automated responses are {status['automation']}.",
        f"{findings_line}. Open incidents: {status['open_incidents']}. "
        f"Unread notifications: {status['unread_notifications']}.",
    ]
    scan = status.get("last_scan")
    if isinstance(scan, dict) and scan.get("scanned_at"):
        lines.append(f"Last scan: {_scan_time_text(scan['scanned_at'])}.")
    latest = engine.store.events(limit=3)
    if latest:
        lines.append("Most recent findings:")
        for row in latest:
            marker = ", verified" if row.get("verified") else ""
            lines.append(f"- {row.get('severity', 'INFO')}: {row.get('title', '')} "
                         f"({row.get('rule_id', '')}{marker})")
    elif status["last_scan"] is None:
        lines.append("No scan has run yet, so there is no detection history to review.")
    else:
        lines.append("The last scan recorded no new findings.")
    if not status["enabled"]:
        lines.append("Monitoring is disabled; enable it from the Sentinel dashboard "
                     "to keep watching this device.")
    lines.append("Findings are detection evidence, not proof of compromise; review "
                 "the evidence and approve any response action yourself.")
    return "\n".join(lines)


_FINDINGS_WORD_RE = re.compile(r"\bfindings?\b", re.I)
_LATEST_WORD_RE = re.compile(r"\b(?:most\s+recent|latest|last)\b", re.I)
_LIST_VERB_RE = re.compile(
    r"\b(?:show|list|display|explain|describe|details?|recap|summari[sz]e|"
    r"what\s+are|what\s+is|which)\b", re.I)
_QUALIFIED_FINDINGS_RE = re.compile(r"\b\w+-[\w-]+\s+findings?\b", re.I)
_AGENT_ONLY_RE = re.compile(
    r"\b(?:why|investigate|should\s+i|how\s+do\s+i|tell\s+me\s+more)\b", re.I)
_NOTIFICATIONS_RE = re.compile(r"\bnotifications?\b", re.I)
_UNREAD_RE = re.compile(r"\bunread\b", re.I)
_MUTATE_RE = re.compile(
    r"\b(?:mark|clear|delete|dismiss|approve|execute|quarantine)\b", re.I)
_SCAN_REQUEST_RE = re.compile(
    r"\b(?:run|start|do|perform|trigger)\b.{0,24}\b(?:scan|checkup)\b", re.I)


def _finding_line(row: dict) -> str:
    parts = [
        str(row.get("rule_id") or "unknown rule"),
        str(row.get("status") or "new"),
        _scan_time_text(row.get("created_at")),
    ]
    return (f"- {row.get('severity', 'INFO')}: {row.get('title', 'Finding')} "
            f"[{', '.join(part for part in parts if part)}] - "
            f"{row.get('subject', '')}".rstrip(" -"))


def findings_answer(engine, question: str) -> str | None:
    """Deterministic findings list/detail answers; explanations stay on the agent."""
    if (not _FINDINGS_WORD_RE.search(question)
            or _NOTIFICATIONS_RE.search(question)
            or _SCAN_REQUEST_RE.search(question)
            or _AGENT_ONLY_RE.search(question)
            or _QUALIFIED_FINDINGS_RE.search(question)
            or not _LIST_VERB_RE.search(question)):
        return None
    rows = engine.store.events(limit=MAX_ROWS)
    if not rows:
        return ("Sentinel has no findings recorded yet. Detection evidence appears "
                "here after a scan records something unexpected.")
    if _LATEST_WORD_RE.search(question):
        return _finding_detail(rows[0])
    counts: dict[str, int] = {}
    for row in rows:
        level = str(row.get("severity") or "INFO")
        counts[level] = counts.get(level, 0) + 1
    severity_text = ", ".join(
        f"{level} {counts[level]}" for level in SEVERITY_ORDER if counts.get(level))
    lines = [f"Sentinel has {len(rows)} stored findings"
             + (f" ({severity_text})" if severity_text else "") + ":"]
    lines.extend(_finding_line(row) for row in rows[:20])
    if len(rows) > 20:
        lines.append(f"... and {len(rows) - 20} more.")
    lines.append("Findings are detection evidence, not proof of compromise; "
                 "review the evidence and approve any response yourself.")
    return "\n".join(lines)


def _finding_detail(row: dict) -> str:
    evidence = row.get("evidence") or {}
    evidence_text = "; ".join(f"{key}={value}" for key, value in
                              list(evidence.items())[:6])
    lines = [
        "Most recent Sentinel finding:",
        f"Severity: {row.get('severity', 'INFO')} (confidence {row.get('confidence', 'n/a')})",
        f"Rule: {row.get('rule_id', 'unknown')}",
        f"Title: {row.get('title', 'Finding')}",
        f"Subject: {row.get('subject', '')}",
        f"Recorded: {_scan_time_text(row.get('created_at')) or 'unknown'}, "
        f"status {row.get('status', 'new')}"
        + (", verified" if row.get("verified") else ", unverified"),
    ]
    if evidence_text:
        lines.append(f"Evidence: {evidence_text}")
    if row.get("recommendation"):
        lines.append(f"Suggested next step: {row['recommendation']}")
    lines.append("This is detection evidence, not proof of compromise; any "
                 "response action needs your explicit approval.")
    return "\n".join(lines)


def notifications_answer(engine, question: str) -> str | None:
    """Deterministic owner-facing notification listing; never marks them read."""
    if not _NOTIFICATIONS_RE.search(question) or _MUTATE_RE.search(question):
        return None
    rows = engine.store.notifications(limit=10,
                                      unread_only=bool(_UNREAD_RE.search(question)))
    if not rows:
        scope = "unread " if _UNREAD_RE.search(question) else ""
        return f"Sentinel has no {scope}notifications right now."
    lines = [f"Sentinel notifications ({len(rows)} shown):"]
    for row in rows:
        stamp = _scan_time_text(row.get("created_at"))
        lines.append(f"- {row.get('title', 'Notification')}"
                     + (f" ({stamp})" if stamp else "")
                     + (f": {row.get('message')}" if row.get("message") else ""))
    return "\n".join(lines)


def scan_answer(engine, question: str) -> str | None:
    """Run one read-only scan for an explicit request; never on a question."""
    if not _SCAN_REQUEST_RE.search(question) or _AGENT_ONLY_RE.search(question):
        return None
    if engine.scan_running:
        return ("A Sentinel scan is already running; the latest stored results "
                "will update when it finishes.")
    result = engine.scan_once()
    status = result.get("status")
    if status == "busy":
        return ("A Sentinel scan is already running; the latest stored results "
                "will update when it finishes.")
    if status != "ok":
        return (f"The scan did not complete (status: {status}). Nothing was "
                "changed on the machine.")
    sources = result.get("sources") or {}
    return (f"I ran one read-only Sentinel scan: {len(result.get('findings', []))} new "
            f"findings, {len(result.get('incidents', []))} new incidents, "
            f"{len(sources)} monitor sources checked. Nothing was blocked, "
            "quarantined, or changed.")


def register_sentinel_tools(registry: ToolRegistry, engine) -> None:
    """Register the read-only Sentinel context tools on a registry."""
    registry.register(ToolDefinition(
        "sentinel.status",
        "Read Sentinel's protection level, finding counts, open incidents, "
        "unread notifications, automation state, and last scan.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        ToolPermission.READ_ONLY, lambda _args: status_summary(engine),
        15, {"type": "object"}))
    registry.register(ToolDefinition(
        "sentinel.findings",
        "List recent security findings recorded by Sentinel, optionally filtered "
        "by minimum severity (INFO, LOW, MEDIUM, HIGH, CRITICAL).",
        {"type": "object", "properties": {
            "limit": {"type": "integer"},
            "min_severity": {"type": "string"}},
         "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: recent_findings(engine, args.get("limit", 20),
                                     args.get("min_severity")),
        15, {"type": "object"}))
    registry.register(ToolDefinition(
        "sentinel.incidents",
        "List Sentinel security incidents with severity, status, and summary.",
        {"type": "object", "properties": {"limit": {"type": "integer"}},
         "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: open_incidents(engine, args.get("limit", 10)),
        15, {"type": "object"}))
    registry.register(ToolDefinition(
        "sentinel.connections",
        "List live established network connections to public addresses with "
        "their owning process. Read-only snapshot; never blocks or changes anything.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        ToolPermission.READ_ONLY, lambda _args: public_connections(engine),
        20, {"type": "object"}, parallel_safe=False))
    registry.register(ToolDefinition(
        "sentinel.report",
        "Build Sentinel's deterministic daily security report with counts and "
        "markdown. Optionally pass an ISO date (YYYY-MM-DD).",
        {"type": "object", "properties": {"day": {"type": "string"}},
         "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: daily_report(engine, args.get("day")),
        30, {"type": "object"}))
    registry.register(ToolDefinition(
        "sentinel.actions",
        "List Sentinel response actions and their approval status. This only "
        "reads recommendations; approval and execution stay owner-only.",
        {"type": "object", "properties": {"status": {"type": "string"}},
         "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: pending_actions(engine, args.get("status")),
        15, {"type": "object"}))
    registry.register(ToolDefinition(
        "sentinel.scan",
        "Run one read-only Sentinel detection scan over processes, network "
        "connections, persistence, logons, and protected files, then return the "
        "new findings and incidents.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        ToolPermission.READ_ONLY, lambda _args: run_scan(engine),
        120, {"type": "object"}, parallel_safe=False, idempotent=False))
