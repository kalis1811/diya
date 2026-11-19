"""Local, privacy-preserving storage for Sentinel events, incidents and allowlists.

Security telemetry stays on this laptop: events are append-only JSONL with a
bounded file size and a retention window, incidents and allowlist entries live
in small atomically replaced JSON files. MongoDB is deliberately not used for
security events so monitoring keeps working offline and never leaks data
through a shared database.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4

from brain.sentinel.models import (
    FINDING_STATUSES,
    PROTECTION_LEVELS,
    Finding,
    Incident,
    Severity,
)

ALLOWLIST_KINDS = ("process_path", "file_path", "remote_ip", "domain", "scan_host",
                   "finding")
_PATH_KINDS = {"process_path", "file_path"}
_DEFAULT_MAX_BYTES = 5 * 1024 * 1024
_MAX_NOTIFICATIONS = 200
_MAX_ACTIONS = 200
_MAX_ASSESSMENTS = 100
_MAX_DISMISSALS = 20


def _as_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _normalize(kind: str, value: str) -> str:
    if kind not in ALLOWLIST_KINDS:
        raise ValueError(f"Allowlist kind must be one of {ALLOWLIST_KINDS}")
    text = str(value).strip()
    if not text:
        raise ValueError("Allowlist value must not be blank")
    if kind in _PATH_KINDS:
        return text.replace("/", "\\").casefold()
    return text.casefold()


class SentinelStore:
    def __init__(self, data_dir: Path, retention_days: int = 30,
                 max_bytes: int = _DEFAULT_MAX_BYTES):
        if max_bytes < 512:
            raise ValueError("max_bytes must be at least 512")
        self.data_dir = Path(data_dir)
        self.retention_days = retention_days
        self.max_bytes = max_bytes
        self.event_path = self.data_dir / "events.jsonl"
        self.incident_path = self.data_dir / "incidents.json"
        self.allowlist_path = self.data_dir / "allowlist.json"
        self.notification_path = self.data_dir / "notifications.json"
        self.action_path = self.data_dir / "actions.json"
        self.protection_path = self.data_dir / "protection.json"
        self.assessment_path = self.data_dir / "assessments.json"
        self.learning_path = self.data_dir / "learning.json"
        self._lock = Lock()

    # -- events ---------------------------------------------------------
    def append_event(self, finding: Finding | dict) -> dict:
        event = finding.to_dict() if isinstance(finding, Finding) else dict(finding)
        if not event.get("dedupe_key"):
            event["dedupe_key"] = (
                f"{event.get('rule_id', '')}:{event.get('subject', '')}".casefold())
        self.data_dir.mkdir(parents=True, exist_ok=True)
        line = json.dumps(event, ensure_ascii=False)
        with self._lock:
            with self.event_path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
            if self.event_path.stat().st_size > self.max_bytes:
                self._rotate()
        return event

    def _rotate(self) -> None:
        keep = max(self.max_bytes // 2, 256)
        with self.event_path.open("rb") as stream:
            stream.seek(0, 2)
            end = stream.tell()
            stream.seek(max(0, end - keep))
            if end > keep:
                stream.readline()
            tail = stream.read()
        temporary = self.event_path.with_suffix(self.event_path.suffix + ".tmp")
        temporary.write_bytes(tail)
        temporary.replace(self.event_path)

    def _read_events(self) -> list[dict]:
        if not self.event_path.exists():
            return []
        rows = []
        with self._lock:
            try:
                with self.event_path.open("rb") as stream:
                    stream.seek(0, 2)
                    end = stream.tell()
                    stream.seek(max(0, end - self.max_bytes))
                    if end > self.max_bytes:
                        stream.readline()
                    lines = stream.readlines()
            except OSError:
                return []
        for line in lines:
            try:
                row = json.loads(line.decode("utf-8"))
            except (json.JSONDecodeError, TypeError, UnicodeDecodeError):
                continue
            if isinstance(row, dict) and row.get("rule_id"):
                rows.append(row)
        return rows

    def events(self, limit: int = 50,
               min_severity: Severity | str | None = None) -> list[dict]:
        threshold = Severity.parse(min_severity) if min_severity else None
        rows = self._read_events()
        if threshold is not None:
            rows = [row for row in rows
                    if Severity.parse(row["severity"]).rank >= threshold.rank]
        rows.reverse()
        rows.sort(key=lambda row: str(row.get("created_at", "")), reverse=True)
        selected = rows[:max(1, min(int(limit), 1000))]
        return self._overlay_learned_status(selected)

    def get_event(self, event_id: str) -> dict | None:
        wanted = str(event_id).strip()
        if not wanted:
            return None
        return next((row for row in self._read_events()
                     if str(row.get("id") or "") == wanted), None)

    def is_duplicate(self, dedupe_key: str, within_seconds: int = 900,
                     now: datetime | None = None) -> bool:
        if within_seconds <= 0:
            return False
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(seconds=within_seconds)
        for row in self._read_events():
            if row.get("dedupe_key") != dedupe_key:
                continue
            try:
                if _as_datetime(row["created_at"]) >= cutoff:
                    return True
            except (KeyError, ValueError):
                continue
        return False

    def prune(self, now: datetime | None = None) -> int:
        if not self.event_path.exists():
            return 0
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=self.retention_days)
        rows = self._read_events()
        kept = []
        for row in rows:
            try:
                if _as_datetime(row["created_at"]) >= cutoff:
                    kept.append(row)
            except (KeyError, ValueError):
                continue
        removed = len(rows) - len(kept)
        if removed:
            with self._lock:
                temporary = self.event_path.with_suffix(self.event_path.suffix + ".tmp")
                temporary.write_text(
                    "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept),
                    encoding="utf-8")
                temporary.replace(self.event_path)
        return removed

    # -- allowlist ------------------------------------------------------
    def _read_allowlist(self) -> list[dict]:
        if not self.allowlist_path.exists():
            return []
        try:
            data = json.loads(self.allowlist_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Sentinel allowlist at {self.allowlist_path} is unreadable: {exc}") from exc
        return [entry for entry in data if isinstance(entry, dict)]

    def _write_allowlist(self, entries: list[dict]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.allowlist_path.with_suffix(self.allowlist_path.suffix + ".tmp")
        temporary.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.allowlist_path)

    def add_allowlist(self, kind: str, value: str, reason: str = "") -> dict:
        normalized = _normalize(kind, value)
        with self._lock:
            entries = self._read_allowlist()
            for entry in entries:
                if entry.get("kind") == kind and entry.get("value") == normalized:
                    return entry
            entry = {"kind": kind, "value": normalized,
                     "reason": reason.strip(),
                     "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            entries.append(entry)
            self._write_allowlist(entries)
            return entry

    def remove_allowlist(self, kind: str, value: str) -> bool:
        normalized = _normalize(kind, value)
        with self._lock:
            entries = self._read_allowlist()
            kept = [entry for entry in entries
                    if not (entry.get("kind") == kind and entry.get("value") == normalized)]
            if len(kept) == len(entries):
                return False
            self._write_allowlist(kept)
            return True

    def allowlist(self) -> list[dict]:
        return list(self._read_allowlist())

    def is_allowed(self, kind: str, value: str) -> bool:
        try:
            normalized = _normalize(kind, value)
        except ValueError:
            return False
        return any(entry.get("kind") == kind and entry.get("value") == normalized
                   for entry in self._read_allowlist())

    # -- learning -------------------------------------------------------
    def _read_learning(self) -> dict:
        if not self.learning_path.exists():
            return {"version": 1, "patterns": {}}
        try:
            data = json.loads(self.learning_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Sentinel learning state at {self.learning_path} is "
                f"unreadable: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("patterns"), dict):
            raise RuntimeError(
                f"Sentinel learning state at {self.learning_path} has an "
                "unsupported format")
        data.setdefault("version", 1)
        return data

    def _write_learning(self, payload: dict) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.learning_path.with_suffix(
            self.learning_path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.learning_path)

    def _overlay_learned_status(self, rows: list[dict]) -> list[dict]:
        patterns = self._read_learning().get("patterns") or {}
        overlayed = []
        for row in rows:
            pattern = patterns.get(str(row.get("dedupe_key") or "").casefold())
            if pattern and pattern.get("status"):
                row = dict(row, status=pattern["status"])
            overlayed.append(row)
        return overlayed

    def learning_patterns(self) -> list[dict]:
        payload = self._read_learning()
        return [dict(pattern, dismissals=list(pattern.get("dismissals") or []))
                for pattern in payload["patterns"].values()
                if isinstance(pattern, dict) and pattern.get("dedupe_key")]

    def set_finding_status(self, event: dict, status: str,
                           now: datetime | None = None) -> dict:
        status = str(status).strip().casefold()
        if status not in FINDING_STATUSES:
            raise ValueError(f"Finding status must be one of {FINDING_STATUSES}")
        rule_id = str(event.get("rule_id") or "").strip()
        subject = str(event.get("subject") or "").strip()
        key = str(event.get("dedupe_key") or f"{rule_id}:{subject}").strip().casefold()
        if not rule_id or not key:
            raise ValueError("A finding needs a rule_id and subject to learn from")
        stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        with self._lock:
            payload = self._read_learning()
            pattern = payload["patterns"].get(key) or {
                "dedupe_key": key, "dismissals": [], "status": "new"}
            pattern["rule_id"] = rule_id
            pattern["subject"] = subject
            pattern["status"] = status
            pattern["updated_at"] = stamp
            if status in {"dismissed", "false_positive"}:
                pattern["dismissals"] = (
                    list(pattern.get("dismissals") or []) + [stamp])[-_MAX_DISMISSALS:]
            else:
                pattern["dismissals"] = []
                pattern.pop("ignored_at", None)
                pattern.pop("ignored_until", None)
            payload["patterns"][key] = pattern
            self._write_learning(payload)
        return dict(pattern, dismissals=list(pattern["dismissals"]))

    def set_learning_ignored(self, dedupe_key: str, until: datetime,
                             now: datetime | None = None) -> dict:
        key = str(dedupe_key).strip().casefold()
        stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        with self._lock:
            payload = self._read_learning()
            pattern = payload["patterns"].get(key)
            if pattern is None:
                raise ValueError("No learned pattern matches that dedupe_key")
            pattern["ignored_at"] = stamp
            pattern["ignored_until"] = until.isoformat(timespec="seconds")
            self._write_learning(payload)
        return {"dedupe_key": key, "ignored_at": pattern["ignored_at"],
                "ignored_until": pattern["ignored_until"]}

    # -- incidents ------------------------------------------------------
    def _read_incidents(self) -> list[dict]:
        if not self.incident_path.exists():
            return []
        try:
            data = json.loads(self.incident_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Sentinel incidents at {self.incident_path} are unreadable: {exc}") from exc
        return [row for row in data if isinstance(row, dict)]

    def save_incident(self, incident: Incident | dict) -> dict:
        record = incident.to_dict() if isinstance(incident, Incident) else dict(incident)
        if not record.get("id"):
            raise ValueError("Incident record needs an id")
        with self._lock:
            rows = self._read_incidents()
            rows = [row for row in rows if row.get("id") != record["id"]]
            rows.append(record)
            self.data_dir.mkdir(parents=True, exist_ok=True)
            temporary = self.incident_path.with_suffix(self.incident_path.suffix + ".tmp")
            temporary.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
            temporary.replace(self.incident_path)
        return record

    def incidents(self, limit: int = 20) -> list[dict]:
        rows = self._read_incidents()
        rows.sort(key=lambda row: str(row.get("updated_at", row.get("created_at", ""))),
                  reverse=True)
        return rows[:max(1, min(int(limit), 200))]

    def get_incident(self, incident_id: str) -> dict | None:
        return next((row for row in self._read_incidents()
                     if row.get("id") == incident_id), None)

    def events_between(self, start: datetime, end: datetime,
                       limit: int = 5000) -> list[dict]:
        rows = []
        for row in self._read_events():
            try:
                created = _as_datetime(row["created_at"])
            except (KeyError, ValueError):
                continue
            if start <= created < end:
                rows.append(row)
        rows.sort(key=lambda row: str(row.get("created_at", "")), reverse=True)
        return rows[:limit]

    # -- notifications --------------------------------------------------
    def _read_notifications(self) -> list[dict]:
        if not self.notification_path.exists():
            return []
        try:
            data = json.loads(self.notification_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Sentinel notifications at {self.notification_path} are "
                f"unreadable: {exc}") from exc
        return [row for row in data if isinstance(row, dict)]

    def _write_notifications(self, rows: list[dict]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.notification_path.with_suffix(
            self.notification_path.suffix + ".tmp")
        temporary.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.notification_path)

    def add_notification(self, severity: str | Severity, title: str, message: str,
                         finding_ids: list[str] | tuple[str, ...] = (),
                         incident_id: str | None = None) -> dict:
        level = Severity.parse(severity)
        title = str(title).strip()
        message = str(message).strip()
        if not title or not message:
            raise ValueError("Notification title and message must not be blank")
        record = {"id": uuid4().hex, "severity": level.value, "title": title,
                  "message": message, "finding_ids": list(finding_ids),
                  "incident_id": incident_id, "read": False,
                  "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with self._lock:
            rows = self._read_notifications()
            rows.insert(0, record)
            self._write_notifications(rows[:_MAX_NOTIFICATIONS])
        return record

    def notifications(self, limit: int = 50, unread_only: bool = False) -> list[dict]:
        rows = self._read_notifications()
        if unread_only:
            rows = [row for row in rows if not row.get("read")]
        return rows[:max(1, min(int(limit), 200))]

    def mark_notifications_read(self, ids: list[str] | None = None) -> int:
        wanted = None if ids is None else {str(item) for item in ids}
        with self._lock:
            rows = self._read_notifications()
            marked = 0
            for row in rows:
                if row.get("read"):
                    continue
                if wanted is None or row.get("id") in wanted:
                    row["read"] = True
                    marked += 1
            if marked:
                self._write_notifications(rows)
        return marked

    def unread_notification_count(self) -> int:
        return sum(1 for row in self._read_notifications() if not row.get("read"))

    def has_notification_for_incident(self, incident_id: str) -> bool:
        return any(row.get("incident_id") == incident_id
                   for row in self._read_notifications())

    # -- response actions -----------------------------------------------
    def _read_actions(self) -> list[dict]:
        if not self.action_path.exists():
            return []
        try:
            data = json.loads(self.action_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Sentinel actions at {self.action_path} are unreadable: {exc}"
            ) from exc
        return [row for row in data if isinstance(row, dict)]

    def _write_actions(self, rows: list[dict]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.action_path.with_suffix(self.action_path.suffix + ".tmp")
        temporary.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.action_path)

    def save_action(self, action: dict) -> dict:
        record = dict(action)
        if not record.get("id"):
            raise ValueError("Action record needs an id")
        with self._lock:
            rows = [row for row in self._read_actions() if row.get("id") != record["id"]]
            rows.insert(0, record)
            self._write_actions(rows[:_MAX_ACTIONS])
        return record

    def actions(self, limit: int = 50, status: str | None = None) -> list[dict]:
        rows = self._read_actions()
        if status:
            rows = [row for row in rows if row.get("status") == status]
        return rows[:max(1, min(int(limit), 200))]

    def get_action(self, action_id: str) -> dict | None:
        return next((row for row in self._read_actions()
                     if row.get("id") == action_id), None)

    # -- protection level -----------------------------------------------
    def _read_protection(self) -> dict:
        if not self.protection_path.exists():
            return {}
        try:
            data = json.loads(self.protection_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Sentinel protection level at {self.protection_path} is "
                f"unreadable: {exc}") from exc
        return data if isinstance(data, dict) else {}

    def _write_protection(self, payload: dict) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.protection_path.with_suffix(
            self.protection_path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload) + "\n", encoding="utf-8")
        temporary.replace(self.protection_path)

    def protection_level(self) -> str:
        if not self.protection_path.exists():
            return "guardian"
        level = str(self._read_protection().get("level") or "")
        if level not in PROTECTION_LEVELS:
            raise RuntimeError(
                f"Sentinel protection level at {self.protection_path} is invalid: "
                f"{level!r}")
        return level

    def set_protection_level(self, level: str) -> str:
        if level not in PROTECTION_LEVELS:
            raise ValueError(f"Protection level must be one of {PROTECTION_LEVELS}")
        payload = self._read_protection()
        payload["level"] = level
        self._write_protection(payload)
        return level

    def automation_stopped(self) -> bool:
        return self._read_protection().get("automation") == "stopped"

    def set_automation_stopped(self, stopped: bool) -> bool:
        payload = self._read_protection()
        payload["level"] = self.protection_level()
        payload["automation"] = "stopped" if stopped else "active"
        self._write_protection(payload)
        return bool(stopped)

    # -- assessments ----------------------------------------------------
    def _read_assessments(self) -> list[dict]:
        if not self.assessment_path.exists():
            return []
        try:
            data = json.loads(self.assessment_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Sentinel assessments at {self.assessment_path} are unreadable: "
                f"{exc}") from exc
        return [row for row in data if isinstance(row, dict)]

    def _write_assessments(self, rows: list[dict]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.assessment_path.with_suffix(
            self.assessment_path.suffix + ".tmp")
        temporary.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.assessment_path)

    def save_assessment(self, record: dict) -> dict:
        row = dict(record)
        if not row.get("id"):
            raise ValueError("Assessment record needs an id")
        with self._lock:
            rows = [item for item in self._read_assessments()
                    if item.get("id") != row["id"]]
            rows.insert(0, row)
            self._write_assessments(rows[:_MAX_ASSESSMENTS])
        return row

    def assessments(self, limit: int = 20) -> list[dict]:
        return self._read_assessments()[:max(1, min(int(limit), 100))]

    def get_assessment(self, assessment_id: str) -> dict | None:
        return next((row for row in self._read_assessments()
                     if row.get("id") == assessment_id), None)
