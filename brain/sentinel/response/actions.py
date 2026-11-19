"""Deterministic defensive action proposals and the approval-gated executor.

Proposals are created from high-confidence findings only. Nothing here touches
the system until an owner approval and an explicit execute call; the emergency
stop blocks execution even for approved actions.
"""
from __future__ import annotations

import ipaddress
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from brain.sentinel.models import Finding, Severity
from brain.sentinel.response.backends import ActionUnavailable
from brain.sentinel.store import SentinelStore

Allowlist = Callable[[str, str], bool]
_PROPOSAL_MIN_CONFIDENCE = 0.7
_ACTIVE_STATUSES = {"proposed", "approved", "denied", "executed", "restored"}


class ActionNotAllowed(RuntimeError):
    """Raised when an action is executed without approval or during a stop."""


class ActionFailed(RuntimeError):
    """Raised when a backend fails while applying an approved action."""


def propose_for(finding: Finding, allowlist: Allowlist) -> list[tuple[str, str, str]]:
    """Map a finding to (kind, target, reason) proposals; conservative by design."""
    if (finding.severity.rank < Severity.HIGH.rank
            or finding.confidence < _PROPOSAL_MIN_CONFIDENCE):
        return []
    rule = finding.rule_id
    evidence = finding.evidence if isinstance(finding.evidence, dict) else {}

    if rule == "process.office_child_shell":
        pid = evidence.get("pid")
        exe = str(evidence.get("exe") or "")
        if pid is None or (exe and allowlist("process_path", exe)):
            return []
        return [("terminate_process", str(int(pid)),
                 f"Office application spawned {finding.subject}")]

    if rule == "file.startup_change":
        if allowlist("file_path", finding.subject):
            return []
        return [("quarantine_file", finding.subject,
                 "Startup location changed outside the allowlist")]

    if rule == "logon.security_log_cleared":
        return [("preserve_evidence", finding.subject,
                 "Security log was cleared; preserve what remains")]

    if rule == "logon.failed_burst" and evidence.get("success_after_failures"):
        source = str(evidence.get("source_ip") or "")
        try:
            address = ipaddress.ip_address(source)
        except ValueError:
            return []
        if address.is_loopback or address.is_unspecified:
            return []
        if allowlist("remote_ip", source):
            return []
        return [("block_remote_ip", source,
                 "Repeated failed logons followed by a success from this address"),
                ("preserve_evidence", source,
                 "Record the source address for the incident timeline")]

    if rule in {"persistence.new_autorun", "persistence.new_service",
                "persistence.new_scheduled_task"}:
        return [("preserve_evidence", finding.subject,
                 "New persistence entry; preserve context before changing anything")]

    return []


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ActionManager:
    def __init__(self, store: SentinelStore, *,
                 backends: dict[str, Callable[[str], dict]] | None = None,
                 automation_check: Callable[[], bool] | None = None):
        self.store = store
        self._backends = dict(backends or {})
        self._automation_check = automation_check or (lambda: True)

    def propose(self, findings: list[Finding]) -> list[dict]:
        existing = {(row.get("kind"), str(row.get("target", "")).casefold())
                    for row in self.store.actions(limit=200)
                    if row.get("status") in _ACTIVE_STATUSES}
        created = []
        for finding in findings:
            for kind, target, reason in propose_for(finding, self.store.is_allowed):
                key = (kind, target.casefold())
                if key in existing:
                    continue
                stamp = _now()
                record = {
                    "id": uuid4().hex, "kind": kind, "target": target,
                    "reason": reason, "finding_id": finding.id,
                    "status": "proposed", "created_at": stamp,
                    "updated_at": stamp, "executed_at": None,
                    "result": None, "error": "",
                }
                self.store.save_action(record)
                existing.add(key)
                created.append(record)
        return created

    def _require(self, action_id: str) -> dict:
        row = self.store.get_action(action_id)
        if row is None:
            raise ActionNotAllowed(f"No Sentinel action with id {action_id}")
        return row

    def _set_status(self, row: dict, status: str, **fields) -> dict:
        row = dict(row)
        row.update(fields)
        row["status"] = status
        row["updated_at"] = _now()
        return self.store.save_action(row)

    def approve(self, action_id: str) -> dict:
        row = self._require(action_id)
        status = row.get("status")
        if status != "proposed":
            raise ActionNotAllowed(
                f"Action {action_id} is {status}; only proposed actions can be approved")
        return self._set_status(row, "approved")

    def deny(self, action_id: str) -> dict:
        row = self._require(action_id)
        if row.get("status") not in {"proposed", "approved"}:
            raise ActionNotAllowed(
                f"Action {action_id} is {row.get('status')}; it cannot be denied")
        return self._set_status(row, "denied")

    def execute(self, action_id: str) -> dict:
        row = self._require(action_id)
        status = row.get("status")
        if status != "approved":
            raise ActionNotAllowed(
                f"Action {action_id} is {status}; approval is required before execution")
        if not self._automation_check():
            raise ActionNotAllowed(
                "Sentinel emergency stop is engaged; release it before executing actions")
        backend = self._backends.get(str(row.get("kind")))
        if backend is None:
            raise ActionUnavailable(
                f"No backend is configured for {row.get('kind')}; this action "
                "needs administrator rights or an enabled backend")
        try:
            result = backend(str(row.get("target")))
        except ActionUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 - record failure, then surface it
            self._set_status(row, "failed", error=f"{type(exc).__name__}: {exc}")
            raise ActionFailed(f"Action {action_id} failed: {exc}") from exc
        return self._set_status(row, "executed", executed_at=_now(),
                                result=result, error="")

    def restore(self, action_id: str) -> dict:
        row = self._require(action_id)
        if row.get("kind") != "quarantine_file" or row.get("status") != "executed":
            raise ActionNotAllowed(
                "Only an executed quarantine action can be restored")
        backend = self._backends.get("restore_file")
        if backend is None:
            raise ActionUnavailable(
                "No restore backend is configured; restore the file manually "
                "from the quarantine folder")
        result = dict(row.get("result") or {})
        try:
            outcome = backend(str(result.get("quarantine_path") or ""))
        except ActionUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 - surface restore failures
            raise ActionFailed(f"Restore of {action_id} failed: {exc}") from exc
        return self._set_status(row, "restored", result={**result, **outcome})
