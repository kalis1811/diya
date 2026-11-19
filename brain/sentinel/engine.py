"""Sentinel scan engine: collect, detect, deduplicate, record, recover.

One scan is a bounded, read-only pass. All thresholds are deterministic; the
engine never executes response actions, and the emergency stop only disables
future automated actions (none exist in this phase).
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from brain.sentinel.incidents import IncidentManager
from brain.sentinel.models import Severity
from brain.sentinel.monitoring import MonitorUnavailable
from brain.sentinel.monitoring.file_integrity_monitor import (
    FileIntegrityMonitor,
    diff_snapshots,
)
from brain.sentinel.monitoring.login_monitor import LoginMonitor
from brain.sentinel.monitoring.network_monitor import NetworkMonitor
from brain.sentinel.monitoring.persistence_monitor import PersistenceMonitor
from brain.sentinel.monitoring.process_monitor import ProcessMonitor
from brain.sentinel.response.actions import ActionManager
from brain.sentinel.rules import ScanInputs, evaluate
from brain.sentinel.scanning.assessments import AssessmentManager
from brain.sentinel.store import SentinelStore

_STATE_VERSION = 1


def _autorun_key(entry) -> str:
    return f"{entry.source}|{entry.location}|{entry.name}|{entry.command}".casefold()


class SentinelEngine:
    def __init__(self, store: SentinelStore, *,
                 process_monitor=None, network_monitor=None,
                 persistence_monitor=None, login_monitor=None,
                 file_monitor: FileIntegrityMonitor | None = None,
                 action_backends: dict | None = None,
                 protected_paths: tuple = (),
                 assessment_runner=None,
                 dedupe_seconds: int = 900,
                 incident_threshold: Severity = Severity.HIGH,
                 clock: Callable[[], datetime] | None = None):
        self.store = store
        self.process_monitor = process_monitor or ProcessMonitor()
        self.network_monitor = network_monitor or NetworkMonitor()
        self.persistence_monitor = persistence_monitor or PersistenceMonitor()
        self.login_monitor = login_monitor or LoginMonitor()
        self.file_monitor = file_monitor
        self.dedupe_seconds = dedupe_seconds
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._incidents = IncidentManager(store, threshold=incident_threshold)
        self._actions = ActionManager(
            store, backends=action_backends,
            automation_check=lambda: self._automation_active)
        self.assessments = AssessmentManager(store, runner=assessment_runner)
        self.protected_paths = tuple(protected_paths)
        self.state_path: Path = store.data_dir / "state.json"
        self.evidence_dir: Path = store.data_dir / "evidence"
        self._scan_lock = Lock()
        self._enabled = False
        # Owner state survives restarts: a stop must never silently release.
        self._automation_active = not store.automation_stopped()
        self.last_scan: dict | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> bool:
        self._enabled = bool(enabled)
        return self._enabled

    @property
    def automation_active(self) -> bool:
        return self._automation_active

    @property
    def actions(self) -> ActionManager:
        return self._actions

    @property
    def protection_level(self) -> str:
        return self.store.protection_level()

    def set_protection_level(self, level: str) -> str:
        return self.store.set_protection_level(level)

    @property
    def scan_running(self) -> bool:
        return self._scan_lock.locked()

    def engage_emergency_stop(self) -> bool:
        self.store.set_automation_stopped(True)
        self._automation_active = False
        return True

    def release_emergency_stop(self) -> bool:
        self.store.set_automation_stopped(False)
        self._automation_active = True
        return True

    # -- state ----------------------------------------------------------
    def _load_state(self) -> dict | None:
        if not self.state_path.exists():
            return None
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Sentinel state at {self.state_path} is unreadable: {exc}") from exc
        if not isinstance(state, dict) or state.get("version") != _STATE_VERSION:
            raise RuntimeError(
                f"Sentinel state at {self.state_path} has an unsupported format; "
                "move it aside to rebuild the monitoring baseline")
        return state

    def _save_state(self, state: dict) -> None:
        self.store.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.state_path)

    @staticmethod
    def _collect(collector: Callable[[], object], default):
        try:
            return collector(), {"status": "ok"}
        except MonitorUnavailable as exc:
            return default, {"status": "unavailable", "detail": str(exc)}
        except Exception as exc:  # noqa: BLE001 - one broken source must not hide others
            return default, {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}

    def _notify(self, incidents, accepted) -> None:
        """Guardian notifications: one per HIGH+ incident, never per repeat scan."""
        for incident in incidents:
            if incident.severity.rank < Severity.HIGH.rank:
                continue
            if self.store.has_notification_for_incident(incident.id):
                continue
            top = next((finding for finding in accepted
                        if finding.id in incident.finding_ids), None)
            detail = f"{top.rule_id}: {top.title}." if top else ""
            self.store.add_notification(
                incident.severity, incident.title,
                f"{detail} {incident.summary}".strip(),
                finding_ids=incident.finding_ids, incident_id=incident.id)

    def _preserve_incident_evidence(self, incident, sources: dict,
                                    stamp: str) -> None:
        """Level 3: write a non-destructive evidence bundle for each incident."""
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        bundle = self.evidence_dir / f"incident-{incident.id}.json"
        if bundle.exists():
            return
        payload = {"incident": incident.to_dict(), "sources": sources,
                   "captured_at": stamp}
        temporary = bundle.with_suffix(bundle.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        temporary.replace(bundle)

    # -- scan -----------------------------------------------------------
    def scan_once(self, now: datetime | None = None) -> dict:
        if not self._scan_lock.acquire(blocking=False):
            return {"status": "busy"}
        try:
            now = now or self.clock()
            stamp = now.isoformat(timespec="seconds")
            state = self._load_state()
            baseline = state is None
            if state is None:
                state = {"version": _STATE_VERSION}
            sources: dict[str, dict] = {}

            procs, proc_status = self._collect(lambda: self.process_monitor.snapshot(), [])
            sources["process"] = proc_status
            conns, sources["network"] = self._collect(
                lambda: self.network_monitor.snapshot(), [])
            autoruns, autores_status = self._collect(
                lambda: self.persistence_monitor.autoruns(), [])
            sources["autoruns"] = autores_status
            services, services_status = self._collect(
                lambda: self.persistence_monitor.services(), [])
            sources["services"] = services_status
            detail = getattr(self.persistence_monitor, "services_detail", None)
            if services_status["status"] == "ok" and detail:
                services_status["detail"] = detail
            tasks, tasks_status = self._collect(
                lambda: self.persistence_monitor.scheduled_tasks(), [])
            sources["scheduled_tasks"] = tasks_status
            logins, login_status = self._collect(lambda: self.login_monitor.recent(), None)
            sources["logon"] = login_status
            files_snapshot = None
            if self.file_monitor is not None:
                files_snapshot, sources["files"] = self._collect(
                    lambda: self.file_monitor.snapshot(), None)
            else:
                sources["files"] = {"status": "disabled"}

            previous_pids = set(state.get("process_pids") or [])
            new_procs = [] if baseline or proc_status["status"] != "ok" else [
                proc for proc in procs if proc.pid not in previous_pids]

            previous_autoruns = set(state.get("autoruns") or [])
            new_autoruns = [] if baseline or autores_status["status"] != "ok" else [
                entry for entry in autoruns if _autorun_key(entry) not in previous_autoruns]

            previous_services = set(state.get("services") or [])
            new_services = [] if baseline or services_status["status"] != "ok" else [
                row for row in services if row.name.casefold() not in previous_services]

            previous_tasks = state.get("tasks")
            if tasks_status["status"] != "ok":
                new_tasks = []
            elif baseline or previous_tasks is None:
                # The first successful scheduled-task snapshot is the task
                # baseline: if the source failed on the very first scan, the
                # recovery scan must not report every stock Windows task as new.
                new_tasks = []
            else:
                known_task_names = set(previous_tasks)
                new_tasks = [row for row in tasks
                             if row.name.casefold() not in known_task_names]

            file_changes = []
            previous_files = state.get("files")
            if (not baseline and files_snapshot is not None
                    and isinstance(previous_files, dict)):
                file_changes = diff_snapshots(previous_files, files_snapshot)

            inputs = ScanInputs(
                new_procs=new_procs, processes=procs, connections=conns,
                new_autoruns=new_autoruns, new_services=new_services,
                new_tasks=new_tasks, login_events=logins,
                file_changes=file_changes)
            accepted = []
            suppressed = 0
            learned_suppressed = 0
            for finding in evaluate(inputs, now=now, allowlist=self.store.is_allowed):
                # Stamp with the scan clock so dedupe windows stay deterministic
                # and testable instead of mixing in wall-clock timestamps.
                finding = replace(finding, created_at=stamp)
                if self.store.is_allowed("finding", finding.dedupe_key):
                    learned_suppressed += 1
                    continue
                if self.store.is_duplicate(finding.dedupe_key, self.dedupe_seconds, now=now):
                    suppressed += 1
                    continue
                self.store.append_event(finding)
                accepted.append(finding)
            incidents = self._incidents.handle(accepted, now=now)
            self._notify(incidents, accepted)

            proposed = []
            level = self.protection_level
            if level in {"active_defense", "incident_response"}:
                proposed = self._actions.propose(accepted)
            if level == "incident_response":
                for incident in incidents:
                    self._preserve_incident_evidence(incident, sources, stamp)

            if proc_status["status"] == "ok":
                state["process_pids"] = sorted(proc.pid for proc in procs)
            if autores_status["status"] == "ok":
                state["autoruns"] = sorted(_autorun_key(entry) for entry in autoruns)
            if services_status["status"] == "ok":
                state["services"] = sorted(row.name.casefold() for row in services)
            if tasks_status["status"] == "ok":
                state["tasks"] = sorted(row.name.casefold() for row in tasks)
            if files_snapshot is not None and sources["files"]["status"] == "ok":
                state["files"] = files_snapshot
            elif "files" not in state:
                state["files"] = None
            state["scanned_at"] = stamp
            self._save_state(state)
            self.store.prune(now=now)

            result = {
                "status": "ok",
                "scanned_at": stamp,
                "baseline": baseline,
                "automation": "active" if self._automation_active else "stopped",
                "findings": [finding.to_dict() for finding in accepted],
                "suppressed": suppressed,
                "learned_suppressed": learned_suppressed,
                "incidents": [incident.to_dict() for incident in incidents],
                "actions": proposed,
                "sources": sources,
            }
            self.last_scan = {"scanned_at": stamp, "baseline": baseline,
                              "suppressed": suppressed, "sources": sources}
            return result
        finally:
            self._scan_lock.release()
