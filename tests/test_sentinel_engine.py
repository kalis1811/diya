import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from brain.sentinel.engine import SentinelEngine
from brain.sentinel.incidents import IncidentManager
from brain.sentinel.models import Finding, Severity
from brain.sentinel.monitoring import MonitorUnavailable
from brain.sentinel.monitoring.persistence_monitor import (
    AutorunEntry,
    ScheduledTaskInfo,
)
from brain.sentinel.monitoring.process_monitor import ProcessInfo
from brain.sentinel.store import SentinelStore

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)
TEMP = r"C:\Users\owner\AppData\Local\Temp"


def _proc(pid, ppid, name, exe):
    return ProcessInfo(pid=pid, ppid=ppid, name=name, exe=exe,
                       cmdline=exe, username="KAMAL\\kamal")


def _finding(severity, category="process", rule_id="process.temp_executable",
             subject=None):
    return Finding(rule_id=rule_id, category=category, severity=severity,
                   confidence=0.7, title=f"{rule_id} on {subject or 'subject'}",
                   subject=subject or rule_id, evidence={"sample": True},
                   recommendation="Review.")


class FakeProcessMonitor:
    def __init__(self, rows=None):
        self.rows = rows or []

    def snapshot(self):
        return list(self.rows)


class FakeNetworkMonitor:
    def __init__(self):
        self.rows = []

    def snapshot(self):
        return list(self.rows)


class FakePersistenceMonitor:
    def __init__(self):
        self.autorun_rows = []
        self.service_rows = []
        self.task_rows = []

    def autoruns(self):
        return list(self.autorun_rows)

    def services(self):
        return list(self.service_rows)

    def scheduled_tasks(self):
        return list(self.task_rows)


class FakeLoginMonitor:
    def __init__(self, events=None, error=None):
        self.events = events or []
        self.error = error

    def recent(self):
        if self.error:
            raise self.error
        return list(self.events)


class FakeFileMonitor:
    def __init__(self, snapshot=None):
        self.current = snapshot or {}

    def snapshot(self):
        return dict(self.current)


def _engine(store, process=None, network=None, persistence=None, login=None,
            files=None, clock=None):
    return SentinelEngine(
        store,
        process_monitor=process or FakeProcessMonitor(),
        network_monitor=network or FakeNetworkMonitor(),
        persistence_monitor=persistence or FakePersistenceMonitor(),
        login_monitor=login or FakeLoginMonitor(),
        file_monitor=files,
        clock=clock or (lambda: NOW))


def test_first_scan_establishes_baseline_without_alerts(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor([_proc(500, 400, "invoice.exe", TEMP + r"\invoice.exe")])
    persistence = FakePersistenceMonitor()
    persistence.autorun_rows = [AutorunEntry("registry", "HKCU\\Run", "Updater",
                                             TEMP + r"\updater.exe")]
    result = _engine(store, process=process, persistence=persistence).scan_once()
    assert result["status"] == "ok"
    assert result["baseline"] is True
    assert result["findings"] == []
    assert result["sources"]["process"]["status"] == "ok"
    assert store.events() == []


def test_second_scan_reports_new_temp_executable_once(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor([_proc(10, 4, "explorer.exe", r"C:\Windows\explorer.exe")])
    engine = _engine(store, process=process)
    engine.scan_once(now=NOW)
    process.rows.append(_proc(500, 10, "invoice.exe", TEMP + r"\invoice.exe"))
    result = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert result["baseline"] is False
    assert [finding["rule_id"] for finding in result["findings"]] == [
        "process.temp_executable"]
    assert len(store.events()) == 1
    assert result["sources"]["process"]["status"] == "ok"


def test_repeated_findings_are_suppressed_by_dedupe_window(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor()
    engine = _engine(store, process=process)
    engine.scan_once(now=NOW)
    process.rows.append(_proc(500, 1, "invoice.exe", TEMP + r"\invoice.exe"))
    engine.scan_once(now=NOW + timedelta(seconds=15))
    process.rows.append(_proc(501, 1, "invoice2.exe", TEMP + r"\invoice.exe"))
    result = engine.scan_once(now=NOW + timedelta(seconds=30))
    assert result["findings"] == []
    assert result["suppressed"] == 1
    assert len(store.events()) == 1


def test_unavailable_login_log_is_reported_without_stopping_the_scan(tmp_path):
    store = SentinelStore(tmp_path)
    login = FakeLoginMonitor(error=MonitorUnavailable(
        "Windows Security event log", "requires administrator rights"))
    result = _engine(store, login=login).scan_once(now=NOW)
    assert result["status"] == "ok"
    assert result["sources"]["logon"]["status"] == "unavailable"
    assert "administrator" in result["sources"]["logon"]["detail"]
    assert result["sources"]["process"]["status"] == "ok"


def test_broken_source_is_reported_as_error_and_other_sources_continue(tmp_path):
    class ExplodingProcessMonitor:
        def snapshot(self):
            raise ValueError("boom")
    store = SentinelStore(tmp_path)
    result = _engine(store, process=ExplodingProcessMonitor()).scan_once(now=NOW)
    assert result["status"] == "ok"
    assert result["sources"]["process"]["status"] == "error"
    assert "boom" in result["sources"]["process"]["detail"]
    assert result["sources"]["network"]["status"] == "ok"


def test_high_severity_finding_opens_an_incident(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor()
    engine = _engine(store, process=process)
    engine.scan_once(now=NOW)
    process.rows.extend([
        _proc(200, 4, "WINWORD.EXE", r"C:\Program Files\Office\WINWORD.EXE"),
        _proc(201, 200, "powershell.exe", r"C:\Windows\System32\powershell.exe"),
    ])
    result = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert [finding["rule_id"] for finding in result["findings"]] == [
        "process.office_child_shell"]
    assert len(result["incidents"]) == 1
    incident = result["incidents"][0]
    assert incident["severity"] == "HIGH"
    assert incident["finding_ids"] == [result["findings"][0]["id"]]
    stored = store.incidents()
    assert [row["id"] for row in stored] == [incident["id"]]


def test_restart_recovers_baselines_and_still_detects_new_activity(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor([_proc(10, 4, "explorer.exe", r"C:\Windows\explorer.exe")])
    _engine(store, process=process).scan_once(now=NOW)
    process.rows.append(_proc(500, 10, "invoice.exe", TEMP + r"\invoice.exe"))
    _engine(store, process=process).scan_once(now=NOW + timedelta(seconds=15))
    events_before = len(store.events())

    restarted_process = FakeProcessMonitor(list(process.rows))
    restarted = _engine(store, process=restarted_process)
    quiet = restarted.scan_once(now=NOW + timedelta(hours=1))
    assert quiet["baseline"] is False
    assert quiet["findings"] == []
    assert len(store.events()) == events_before

    restarted_process.rows.append(_proc(700, 1, "evil.exe", TEMP + r"\evil.exe"))
    detected = restarted.scan_once(now=NOW + timedelta(hours=1, seconds=15))
    assert [finding["subject"] for finding in detected["findings"]] == [
        TEMP + r"\evil.exe"]


def test_corrupt_state_file_fails_loudly(tmp_path):
    store = SentinelStore(tmp_path)
    store.data_dir.mkdir(parents=True, exist_ok=True)
    (store.data_dir / "state.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(RuntimeError) as error:
        _engine(store).scan_once(now=NOW)
    assert "state" in str(error.value).lower()


def test_concurrent_scan_is_rejected_as_busy(tmp_path):
    release = threading.Event()

    class SlowLogin(FakeLoginMonitor):
        def recent(self):
            release.wait(timeout=10)
            return []

    store = SentinelStore(tmp_path)
    engine = _engine(store, login=SlowLogin())
    thread = threading.Thread(target=engine.scan_once, kwargs={"now": NOW})
    thread.start()
    deadline = time.monotonic() + 5
    while not engine.scan_running and time.monotonic() < deadline:
        time.sleep(0.01)
    busy = engine.scan_once(now=NOW)
    assert busy["status"] == "busy"
    release.set()
    thread.join(timeout=10)
    assert not thread.is_alive()


def test_emergency_stop_disables_automation_but_keeps_detection(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor()
    engine = _engine(store, process=process)
    engine.scan_once(now=NOW)
    assert engine.engage_emergency_stop() is True
    assert engine.automation_active is False
    process.rows.append(_proc(500, 1, "invoice.exe", TEMP + r"\invoice.exe"))
    result = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert result["automation"] == "stopped"
    assert len(result["findings"]) == 1
    engine.release_emergency_stop()
    assert engine.automation_active is True


def test_emergency_stop_survives_restart(tmp_path):
    engine = _engine(SentinelStore(tmp_path))
    engine.engage_emergency_stop()
    restarted = _engine(SentinelStore(tmp_path))
    assert restarted.automation_active is False
    restarted.release_emergency_stop()
    assert _engine(SentinelStore(tmp_path)).automation_active is True


def test_emergency_stop_keeps_protection_level(tmp_path):
    store = SentinelStore(tmp_path)
    store.set_protection_level("active_defense")
    engine = _engine(store)
    engine.engage_emergency_stop()
    assert store.automation_stopped() is True
    assert store.protection_level() == "active_defense"
    engine.release_emergency_stop()
    assert store.automation_stopped() is False


def test_state_file_records_baseline_fingerprints(tmp_path):
    store = SentinelStore(tmp_path)
    persistence = FakePersistenceMonitor()
    persistence.autorun_rows = [AutorunEntry("registry", "HKCU\\Run", "OneDrive",
                                             r"C:\OneDrive.exe")]
    _engine(store, persistence=persistence).scan_once(now=NOW)
    state = json.loads((store.data_dir / "state.json").read_text(encoding="utf-8"))
    assert state["version"] == 1
    assert any("onedrive" in item for item in state["autoruns"])


def test_new_autorun_after_baseline_is_detected(tmp_path):
    store = SentinelStore(tmp_path)
    persistence = FakePersistenceMonitor()
    persistence.autorun_rows = [AutorunEntry("registry", "HKCU\\Run", "OneDrive",
                                             r"C:\OneDrive.exe")]
    engine = _engine(store, persistence=persistence)
    engine.scan_once(now=NOW)
    persistence.autorun_rows.append(AutorunEntry(
        "registry", "HKCU\\Run", "Updater", TEMP + r"\updater.exe"))
    result = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert [finding["rule_id"] for finding in result["findings"]] == [
        "persistence.new_autorun"]
    assert result["findings"][0]["severity"] == "HIGH"
    assert len(result["incidents"]) == 1


def _task(name, command=r"C:\Windows\System32\cmd.exe /c exit"):
    return ScheduledTaskInfo(name, command, "SYSTEM", "Ready")


class FailingTaskMonitor(FakePersistenceMonitor):
    def scheduled_tasks(self):
        raise MonitorUnavailable("Scheduled tasks", "schtasks timed out")


def test_first_successful_task_snapshot_is_learned_without_findings(tmp_path):
    store = SentinelStore(tmp_path)
    failed = _engine(store, persistence=FailingTaskMonitor())
    assert failed.scan_once(now=NOW)["sources"]["scheduled_tasks"]["status"] != "ok"
    assert store.events() == []

    persistence = FakePersistenceMonitor()
    persistence.task_rows = [_task(r"\Microsoft\Windows\WOF\WIM-Hash-Validation"),
                             _task(r"\Microsoft\Windows\TaskScheduler\Idle")]
    result = _engine(store, persistence=persistence).scan_once(
        now=NOW + timedelta(seconds=15))
    assert result["baseline"] is False
    assert result["findings"] == []
    assert store.events() == []


def test_task_added_after_the_first_snapshot_is_detected(tmp_path):
    store = SentinelStore(tmp_path)
    _engine(store, persistence=FailingTaskMonitor()).scan_once(now=NOW)

    persistence = FakePersistenceMonitor()
    persistence.task_rows = [_task(r"\Microsoft\Windows\TaskScheduler\Idle")]
    engine = _engine(store, persistence=persistence)
    learned = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert learned["findings"] == []

    persistence.task_rows.append(_task(r"\DiyaHealth"))
    result = engine.scan_once(now=NOW + timedelta(seconds=30))
    assert [finding["rule_id"] for finding in result["findings"]] == [
        "persistence.new_scheduled_task"]
    assert result["findings"][0]["subject"] == r"\DiyaHealth"
    assert result["findings"][0]["severity"] == "LOW"


def test_task_source_recovery_does_not_reflag_known_tasks(tmp_path):
    store = SentinelStore(tmp_path)
    persistence = FakePersistenceMonitor()
    persistence.task_rows = [_task(r"\One"), _task(r"\Two")]
    engine = _engine(store, persistence=persistence)
    engine.scan_once(now=NOW)

    failed = _engine(store, persistence=FailingTaskMonitor())
    failed.scan_once(now=NOW + timedelta(seconds=15))

    result = engine.scan_once(now=NOW + timedelta(seconds=30))
    assert result["findings"] == []
    assert store.events() == []


def test_restart_still_flags_genuinely_new_scheduled_tasks(tmp_path):
    store = SentinelStore(tmp_path)
    persistence = FakePersistenceMonitor()
    persistence.task_rows = [_task(r"\One"), _task(r"\Two")]
    _engine(store, persistence=persistence).scan_once(now=NOW)

    restarted = FakePersistenceMonitor()
    restarted.task_rows = [_task(r"\One"), _task(r"\Two"),
                           _task(r"\Three", "powershell.exe -enc SQBFAFgA")]
    result = _engine(store, persistence=restarted).scan_once(
        now=NOW + timedelta(hours=1))
    assert [finding["subject"] for finding in result["findings"]] == [r"\Three"]
    assert result["findings"][0]["severity"] == "HIGH"
    assert len(result["incidents"]) == 1


def test_incident_manager_attaches_follow_up_findings_to_open_incident(tmp_path):
    store = SentinelStore(tmp_path)
    manager = IncidentManager(store)
    first = manager.handle([_finding(Severity.HIGH)], now=NOW)
    assert len(first) == 1
    second = manager.handle([_finding(Severity.CRITICAL, subject="other")],
                            now=NOW + timedelta(minutes=5))
    assert second[0].id == first[0].id
    rows = store.incidents()
    assert len(rows) == 1
    assert rows[0]["severity"] == "CRITICAL"
    assert len(rows[0]["timeline"]) >= 3


def test_incident_manager_creates_separate_incidents_per_category(tmp_path):
    store = SentinelStore(tmp_path)
    manager = IncidentManager(store)
    incidents = manager.handle([
        _finding(Severity.HIGH, category="process"),
        _finding(Severity.HIGH, category="network", rule_id="network.script_host_public"),
    ], now=NOW)
    assert len(incidents) == 2
    assert {row["severity"] for row in store.incidents()} == {"HIGH"}


def test_low_severity_findings_do_not_open_incidents(tmp_path):
    store = SentinelStore(tmp_path)
    manager = IncidentManager(store)
    assert manager.handle([_finding(Severity.LOW)], now=NOW) == []
    assert store.incidents() == []


def test_scan_records_last_scan_summary_for_status_endpoint(tmp_path):
    store = SentinelStore(tmp_path)
    engine = _engine(store)
    engine.scan_once(now=NOW)
    assert engine.last_scan["sources"]["process"]["status"] == "ok"
    assert engine.last_scan["scanned_at"].startswith("2026-11-19T12:00")


def test_scan_surfaces_partial_service_coverage_detail(tmp_path):
    store = SentinelStore(tmp_path)
    persistence = FakePersistenceMonitor()
    persistence.services_detail = "2 of 300 services could not be read without administrator rights"
    result = _engine(store, persistence=persistence).scan_once(now=NOW)
    services = result["sources"]["services"]
    assert services["status"] == "ok"
    assert "administrator" in services["detail"]
