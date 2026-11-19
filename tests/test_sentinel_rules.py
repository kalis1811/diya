from datetime import datetime, timezone

from brain.sentinel.models import Severity
from brain.sentinel.monitoring.file_integrity_monitor import FileChange
from brain.sentinel.monitoring.network_monitor import ConnectionInfo
from brain.sentinel.monitoring.persistence_monitor import (
    AutorunEntry,
    ScheduledTaskInfo,
    ServiceInfo,
)
from brain.sentinel.monitoring.process_monitor import ProcessInfo
from brain.sentinel.rules import ScanInputs, evaluate

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)
TEMP = r"C:\Users\owner\AppData\Local\Temp"


def _proc(pid, ppid, name, exe):
    return ProcessInfo(pid=pid, ppid=ppid, name=name, exe=exe,
                       cmdline=f"{exe} --flag", username="KAMAL\\kamal")


def _conn(process, remote, port, status="ESTABLISHED"):
    return ConnectionInfo(local_address="192.168.1.20", local_port=51244,
                          remote_address=remote, remote_port=port,
                          status=status, pid=999, process=process)


def _inputs(**overrides) -> ScanInputs:
    data = dict(new_procs=[], processes=[], connections=[], new_autoruns=[],
                new_services=[], new_tasks=[], login_events=[],
                file_changes=[])
    data.update(overrides)
    return ScanInputs(**data)


def _ids(findings):
    return [finding.rule_id for finding in findings]


def test_temp_executable_is_flagged_as_unverified_medium():
    findings = evaluate(_inputs(new_procs=[_proc(
        500, 400, "invoice.exe", TEMP + r"\invoice.exe")]), now=NOW)
    assert _ids(findings) == ["process.temp_executable"]
    finding = findings[0]
    assert finding.severity is Severity.MEDIUM
    assert finding.category == "process"
    assert finding.verified is False
    assert finding.evidence["pid"] == 500
    assert TEMP in finding.subject


def test_allowlisted_process_path_is_skipped():
    findings = evaluate(
        _inputs(new_procs=[_proc(500, 400, "invoice.exe", TEMP + r"\invoice.exe")]),
        now=NOW, allowlist=lambda kind, value: kind == "process_path")
    assert findings == []


def test_trusted_locations_are_not_flagged():
    findings = evaluate(_inputs(new_procs=[
        _proc(500, 4, "explorer.exe", r"C:\Windows\explorer.exe"),
        _proc(501, 4, "code.exe", r"C:\Program Files\Microsoft VS Code\Code.exe"),
    ]), now=NOW)
    assert findings == []


def test_office_spawning_a_shell_is_high_severity():
    processes = [
        _proc(200, 4, "WINWORD.EXE", r"C:\Program Files\Microsoft Office\WINWORD.EXE"),
        _proc(201, 200, "powershell.exe",
              r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"),
    ]
    findings = evaluate(_inputs(new_procs=[processes[1]], processes=processes), now=NOW)
    assert _ids(findings) == ["process.office_child_shell"]
    assert findings[0].severity is Severity.HIGH
    assert findings[0].evidence["parent"] == "WINWORD.EXE"


def test_script_host_public_connection_is_flagged_but_https_and_lan_are_not():
    findings = evaluate(_inputs(connections=[
        _conn("powershell.exe", "93.184.216.34", 4444),
        _conn("powershell.exe", "93.184.216.34", 443),
        _conn("powershell.exe", "192.168.1.7", 4444),
        _conn("chrome.exe", "93.184.216.34", 4444),
    ]), now=NOW)
    assert _ids(findings) == ["network.script_host_public"]
    assert findings[0].evidence["remote_port"] == 4444
    assert findings[0].severity is Severity.MEDIUM


def _logon(event_id, minute, ip="185.220.101.4", user="kamal", success=None):
    from brain.sentinel.monitoring.login_monitor import SecurityEvent
    return SecurityEvent(
        event_id=event_id,
        time=f"2026-11-19T11:{minute:02d}:00+00:00",
        user=user, logon_type="3", ip=ip,
        success=(event_id == 4624) if success is None else success)


def test_five_failed_logons_from_one_address_is_a_burst():
    events = [_logon(4625, minute) for minute in (50, 51, 52, 53, 54)]
    findings = evaluate(_inputs(login_events=events), now=NOW)
    assert _ids(findings) == ["logon.failed_burst"]
    assert findings[0].evidence["failed_count"] == 5
    assert findings[0].evidence["source_ip"] == "185.220.101.4"
    assert findings[0].severity is Severity.MEDIUM


def test_four_failed_logons_is_below_threshold():
    events = [_logon(4625, minute) for minute in (50, 51, 52, 53)]
    assert evaluate(_inputs(login_events=events), now=NOW) == []


def test_success_after_a_burst_raises_severity():
    events = [_logon(4625, minute) for minute in (50, 51, 52, 53, 54)]
    events.append(_logon(4624, 55))
    findings = evaluate(_inputs(login_events=events), now=NOW)
    assert findings[0].rule_id == "logon.failed_burst"
    assert findings[0].severity is Severity.HIGH
    assert findings[0].evidence["success_after_failures"] is True


def test_security_log_cleared_is_critical_and_verified():
    findings = evaluate(_inputs(login_events=[_logon(1102, 30)]), now=NOW)
    assert _ids(findings) == ["logon.security_log_cleared"]
    assert findings[0].severity is Severity.CRITICAL
    assert findings[0].verified is True


def test_new_autorun_from_temp_is_high_and_normal_one_is_low():
    findings = evaluate(_inputs(new_autoruns=[
        AutorunEntry("registry", "HKCU\\Run", "Updater", TEMP + r"\updater.exe"),
        AutorunEntry("registry", "HKCU\\Run", "OneDrive", r"C:\OneDrive\OneDrive.exe"),
    ]), now=NOW)
    by_subject = {finding.subject.rsplit(":", 1)[-1]: finding for finding in findings}
    assert by_subject["Updater"].severity is Severity.HIGH
    assert by_subject["OneDrive"].severity is Severity.LOW
    assert all(finding.verified for finding in findings)


def test_new_service_from_temp_is_high():
    findings = evaluate(_inputs(new_services=[
        ServiceInfo("UpdaterSvc", "Updater", TEMP + r"\svc.exe", "automatic", "running"),
        ServiceInfo("Spooler", "Print Spooler", r"C:\Windows\System32\spoolsv.exe",
                    "automatic", "running"),
    ]), now=NOW)
    assert findings[0].severity is Severity.HIGH
    assert findings[1].severity is Severity.LOW


def test_encoded_scheduled_task_is_high():
    findings = evaluate(_inputs(new_tasks=[
        ScheduledTaskInfo("\\DiyaHealth", r"C:\Tools\health.cmd", "kamal", "Enabled"),
        ScheduledTaskInfo("\\Update", "powershell.exe -enc SQBFAFgA", "kamal", "Enabled"),
    ]), now=NOW)
    assert findings[0].severity is Severity.LOW
    assert findings[1].severity is Severity.HIGH


def test_protected_file_changes_are_medium_but_startup_creation_is_high():
    findings = evaluate(_inputs(file_changes=[
        FileChange(r"C:\Tools\config.json", "modified", "a" * 64, "b" * 64),
        FileChange(r"C:\Users\owner\AppData\Roaming\Microsoft\Windows\Start Menu"
                   r"\Programs\Startup\evil.lnk", "created", None, "c" * 64),
    ]), now=NOW)
    assert [finding.severity for finding in findings] == [Severity.MEDIUM, Severity.HIGH]
    assert all(finding.verified for finding in findings)


def test_allowlisted_protected_file_is_skipped():
    findings = evaluate(_inputs(file_changes=[
        FileChange(r"C:\Tools\config.json", "modified", "a" * 64, "b" * 64)]),
        now=NOW, allowlist=lambda kind, value: kind == "file_path")
    assert findings == []


def test_findings_have_required_evidence_fields():
    findings = evaluate(_inputs(new_procs=[_proc(
        500, 400, "invoice.exe", TEMP + r"\invoice.exe")]), now=NOW)
    finding = findings[0]
    payload = finding.to_dict()
    for key in ("id", "rule_id", "created_at", "category", "severity",
                "confidence", "evidence", "recommendation", "status"):
        assert key in payload
    assert 0.0 <= finding.confidence <= 1.0
