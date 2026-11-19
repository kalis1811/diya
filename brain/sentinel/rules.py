"""Deterministic, evidence-backed detection rules.

Rules receive normalized monitor data and return Findings. They never act on
the system and never claim a compromise: `verified` is only set for events
that themselves are definitive (log cleared, observed file or autorun change).
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from brain.sentinel.models import Finding, Severity
from brain.sentinel.monitoring.file_integrity_monitor import FileChange
from brain.sentinel.monitoring.login_monitor import SecurityEvent
from brain.sentinel.monitoring.network_monitor import ConnectionInfo, is_public_address
from brain.sentinel.monitoring.persistence_monitor import (
    AutorunEntry,
    ScheduledTaskInfo,
    ServiceInfo,
)
from brain.sentinel.monitoring.process_monitor import ProcessInfo

Allowlist = Callable[[str, str], bool]

_TEMP_MARKERS = ("\\appdata\\local\\temp\\", "\\windows\\temp\\", "\\downloads\\")
_SHELL_NAMES = {"cmd.exe", "powershell.exe", "pwsh.exe", "wscript.exe",
                "cscript.exe", "mshta.exe", "rundll32.exe", "regsvr32.exe",
                "certutil.exe", "bitsadmin.exe"}
_OFFICE_NAMES = {"winword.exe", "excel.exe", "powerpnt.exe", "outlook.exe",
                 "msaccess.exe", "acrord32.exe"}
_SCRIPT_HOSTS = {"powershell.exe", "pwsh.exe", "cmd.exe", "wscript.exe",
                 "cscript.exe", "mshta.exe", "rundll32.exe"}
_COMMON_REMOTE_PORTS = {80, 443, 53}
_FAILED_LOGON_WINDOW = timedelta(minutes=10)
_FAILED_LOGON_THRESHOLD = 5
_STARTUP_MARKER = "\\start menu\\programs\\startup\\"


@dataclass
class ScanInputs:
    new_procs: list[ProcessInfo] = field(default_factory=list)
    processes: list[ProcessInfo] = field(default_factory=list)
    connections: list[ConnectionInfo] = field(default_factory=list)
    new_autoruns: list[AutorunEntry] = field(default_factory=list)
    new_services: list[ServiceInfo] = field(default_factory=list)
    new_tasks: list[ScheduledTaskInfo] = field(default_factory=list)
    login_events: list[SecurityEvent] | None = None
    file_changes: list[FileChange] = field(default_factory=list)


def _is_temp_path(value: str) -> bool:
    lowered = str(value or "").casefold()
    return any(marker in lowered for marker in _TEMP_MARKERS)


def _finding(rule_id: str, category: str, severity: Severity, confidence: float,
             title: str, subject: str, evidence: dict, recommendation: str,
             verified: bool = False) -> Finding:
    return Finding(rule_id=rule_id, category=category, severity=severity,
                   confidence=confidence, title=title, subject=subject,
                   evidence=evidence, recommendation=recommendation,
                   verified=verified)


def _temp_executable(inputs: ScanInputs, allowlist: Allowlist) -> list[Finding]:
    findings = []
    for proc in inputs.new_procs:
        if not proc.exe or not _is_temp_path(proc.exe) or allowlist("process_path", proc.exe):
            continue
        findings.append(_finding(
            "process.temp_executable", "process", Severity.MEDIUM, 0.6,
            "Executable launched from a temporary download location",
            proc.exe,
            {"pid": proc.pid, "ppid": proc.ppid, "name": proc.name,
             "exe": proc.exe, "cmdline": proc.cmdline, "username": proc.username},
            "Check the file signature and hash; quarantine it if it is unsigned."))
    return findings


def _office_child_shell(inputs: ScanInputs) -> list[Finding]:
    parents = {proc.pid: proc for proc in inputs.processes}
    findings = []
    for proc in inputs.new_procs:
        name = proc.name.casefold()
        parent = parents.get(proc.ppid)
        if name not in _SHELL_NAMES or parent is None:
            continue
        if parent.name.casefold() not in _OFFICE_NAMES:
            continue
        findings.append(_finding(
            "process.office_child_shell", "process", Severity.HIGH, 0.75,
            "Document application spawned a command shell",
            f"{proc.name}<-{parent.name}",
            {"pid": proc.pid, "process": proc.name, "exe": proc.exe,
             "parent_pid": parent.pid, "parent": parent.name,
             "parent_exe": parent.exe, "cmdline": proc.cmdline},
            "Inspect the document that launched this process; macro malware "
            "commonly uses this pattern."))
    return findings


def _script_host_public(inputs: ScanInputs) -> list[Finding]:
    findings = []
    for conn in inputs.connections:
        if (conn.status != "ESTABLISHED" or conn.process.casefold() not in _SCRIPT_HOSTS
                or conn.remote_port in _COMMON_REMOTE_PORTS
                or not is_public_address(conn.remote_address)):
            continue
        findings.append(_finding(
            "network.script_host_public", "network", Severity.MEDIUM, 0.55,
            "Script interpreter connected to a public address on an uncommon port",
            f"{conn.process}:{conn.remote_address}:{conn.remote_port}",
            {"pid": conn.pid, "process": conn.process,
             "local": f"{conn.local_address}:{conn.local_port}",
             "remote_address": conn.remote_address, "remote_port": conn.remote_port},
            "Confirm the script and destination are expected; investigate the "
            "remote address before taking containment action."))
    return findings


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _logon_key(event: SecurityEvent) -> str:
    return event.ip if event.ip and event.ip not in {"-", "127.0.0.1", "::1"} else \
        f"account:{event.user or 'unknown'}"


def _security_log_cleared(inputs: ScanInputs) -> list[Finding]:
    findings = []
    for event in inputs.login_events or ():
        if event.event_id != 1102:
            continue
        findings.append(_finding(
            "logon.security_log_cleared", "logon", Severity.CRITICAL, 0.95,
            "Windows Security event log was cleared",
            f"{event.user or 'unknown'}@{event.time}",
            {"event_id": 1102, "time": event.time, "user": event.user,
             "domain": event.domain},
            "Attackers often clear the Security log to hide activity. Preserve "
            "existing logs and review account activity immediately.",
            verified=True))
    return findings


def _failed_logon_burst(inputs: ScanInputs) -> list[Finding]:
    events = inputs.login_events or ()
    failures: dict[str, list[SecurityEvent]] = defaultdict(list)
    for event in events:
        if event.event_id == 4625:
            failures[_logon_key(event)].append(event)
    findings = []
    for key, rows in failures.items():
        rows.sort(key=lambda event: _parse_time(event.time))
        latest = _parse_time(rows[-1].time)
        recent = [row for row in rows if _parse_time(row.time) >= latest - _FAILED_LOGON_WINDOW]
        if len(recent) < _FAILED_LOGON_THRESHOLD:
            continue
        first = _parse_time(recent[0].time)
        success = any(
            event.event_id == 4624 and _logon_key(event) == key
            and first < _parse_time(event.time) <= latest + _FAILED_LOGON_WINDOW
            for event in events)
        findings.append(_finding(
            "logon.failed_burst", "logon",
            Severity.HIGH if success else Severity.MEDIUM,
            0.7 if success else 0.8,
            "Repeated failed logons" + (" followed by a successful logon"
                                        if success else ""),
            key,
            {"source_ip": key, "failed_count": len(recent),
             "first_failure": recent[0].time, "last_failure": rows[-1].time,
             "accounts": sorted({row.user for row in recent if row.user}),
             "success_after_failures": success},
            "Review the source address and account activity; if the logons were "
            "not yours, change the account password and restrict remote access."))
    return findings


def _new_autorun(inputs: ScanInputs) -> list[Finding]:
    findings = []
    for entry in inputs.new_autoruns:
        severity = Severity.HIGH if _is_temp_path(entry.command) else Severity.LOW
        findings.append(_finding(
            "persistence.new_autorun", "persistence", severity,
            0.7 if severity is Severity.HIGH else 0.5,
            "New startup entry was added",
            f"{entry.location}:{entry.name}",
            {"source": entry.source, "location": entry.location,
             "name": entry.name, "command": entry.command},
            "Confirm you installed this program; remove the startup entry if not.",
            verified=True))
    return findings


def _new_service(inputs: ScanInputs) -> list[Finding]:
    findings = []
    for service in inputs.new_services:
        severity = Severity.HIGH if _is_temp_path(service.binpath) else Severity.LOW
        findings.append(_finding(
            "persistence.new_service", "persistence", severity,
            0.7 if severity is Severity.HIGH else 0.5,
            "New Windows service was registered",
            service.name or service.binpath,
            {"name": service.name, "display_name": service.display_name,
             "binpath": service.binpath, "start_type": service.start_type,
             "status": service.status},
            "Confirm the service belongs to software you installed.",
            verified=True))
    return findings


def _new_task(inputs: ScanInputs) -> list[Finding]:
    findings = []
    for task in inputs.new_tasks:
        lowered = task.command.casefold()
        suspicious = (_is_temp_path(task.command) or "-enc" in lowered
                      or "encodedcommand" in lowered or "-windowstyle hidden" in lowered)
        findings.append(_finding(
            "persistence.new_scheduled_task", "persistence",
            Severity.HIGH if suspicious else Severity.LOW,
            0.7 if suspicious else 0.4,
            "New scheduled task was created",
            task.name,
            {"name": task.name, "command": task.command, "run_as": task.run_as,
             "state": task.schedule},
            "Confirm the task is expected; encoded or temp-resident commands are "
            "rarely legitimate.", verified=True))
    return findings


def _file_changes(inputs: ScanInputs, allowlist: Allowlist) -> list[Finding]:
    findings = []
    for change in inputs.file_changes:
        if allowlist("file_path", change.path):
            continue
        startup = _STARTUP_MARKER in change.path.casefold()
        findings.append(_finding(
            "file.startup_change" if startup else "file.protected_change",
            "file", Severity.HIGH if startup else Severity.MEDIUM,
            0.7, "Protected startup location changed" if startup
            else "Protected file changed", change.path,
            {"change": change.change, "before_hash": change.before,
             "after_hash": change.after},
            "Verify this change is expected and restore the file if it is not.",
            verified=True))
    return findings


def evaluate(inputs: ScanInputs, *, now: datetime | None = None,
             allowlist: Allowlist | None = None) -> list[Finding]:
    allow = allowlist or (lambda _kind, _value: False)
    findings: list[Finding] = []
    findings.extend(_temp_executable(inputs, allow))
    findings.extend(_office_child_shell(inputs))
    findings.extend(_script_host_public(inputs))
    findings.extend(_security_log_cleared(inputs))
    findings.extend(_failed_logon_burst(inputs))
    findings.extend(_new_autorun(inputs))
    findings.extend(_new_service(inputs))
    findings.extend(_new_task(inputs))
    findings.extend(_file_changes(inputs, allow))
    return findings
