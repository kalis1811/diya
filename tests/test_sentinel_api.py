import base64
import threading
import time

import pytest
from fastapi.testclient import TestClient

from brain.api import create_app
from brain.config import Settings
from brain.sentinel.engine import SentinelEngine
from brain.sentinel.monitoring import MonitorUnavailable
from brain.sentinel.monitoring.process_monitor import ProcessInfo
from brain.sentinel.store import SentinelStore

from conftest import TEST_ADMIN_PASSWORD

TEMP = r"C:\Users\owner\AppData\Local\Temp"


class FakeChatEngine:
    def chunk_count(self):
        return 0


class FakeProcessMonitor:
    def __init__(self):
        self.rows = []

    def snapshot(self):
        return list(self.rows)


class FakeNetworkMonitor:
    def __init__(self):
        self.rows = []

    def snapshot(self):
        return list(self.rows)


class FakePersistenceMonitor:
    def autoruns(self):
        return []

    def services(self):
        return []

    def scheduled_tasks(self):
        return []


class FakeLoginMonitor:
    def __init__(self):
        self.error = None
        self.release = None

    def recent(self):
        if self.release is not None:
            self.release.wait(timeout=10)
        if self.error:
            raise self.error
        return []


class Deployment:
    def __init__(self, tmp_path, enabled=False, backends=None,
                 assessment_runner=None):
        self.settings = Settings(
            raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
            admin_password=TEST_ADMIN_PASSWORD, sentinel_dir=tmp_path / "sentinel",
            sentinel_enabled=enabled, tts_engine="off", stt_engine="off",
            voice_warmup=False)
        self.store = SentinelStore(self.settings.sentinel_dir)
        self.process = FakeProcessMonitor()
        self.login = FakeLoginMonitor()
        self.network = FakeNetworkMonitor()
        self.engine = SentinelEngine(
            self.store, process_monitor=self.process,
            network_monitor=self.network,
            persistence_monitor=FakePersistenceMonitor(),
            login_monitor=self.login, action_backends=backends,
            assessment_runner=assessment_runner)
        self.client = TestClient(create_app(
            engine=FakeChatEngine(), settings=self.settings, sentinel=self.engine))
        token = base64.b64encode(
            f"{self.settings.admin_username}:{TEST_ADMIN_PASSWORD}".encode()).decode()
        self.client.headers["Authorization"] = f"Basic {token}"


def _proc(pid, ppid, name, exe):
    return ProcessInfo(pid=pid, ppid=ppid, name=name, exe=exe,
                       cmdline=exe, username="KAMAL\\kamal")


def test_sentinel_status_defaults_to_guardian_off(tmp_path):
    deployment = Deployment(tmp_path)
    body = deployment.client.get("/sentinel/status").json()
    assert body["enabled"] is False
    assert body["protection_level"] == "guardian"
    assert body["automation"] == "active"
    assert body["retention_days"] == 30
    assert body["events_by_severity"] == {}
    assert body["open_incidents"] == 0
    assert body["last_scan"] is None


def test_sentinel_enable_and_disable_are_audited(tmp_path):
    deployment = Deployment(tmp_path)
    assert deployment.client.post("/sentinel/enable").json()["enabled"] is True
    assert deployment.client.get("/sentinel/status").json()["enabled"] is True
    assert deployment.client.post("/sentinel/disable").json()["enabled"] is False
    entries = deployment.client.get(
        "/admin/software-log", params={"limit": 10}).json()["entries"]
    assert any("Sentinel" in entry["summary"] for entry in entries)


def test_sentinel_scan_reports_baseline_then_real_findings(tmp_path):
    deployment = Deployment(tmp_path)
    deployment.process.rows = [_proc(10, 4, "explorer.exe", r"C:\Windows\explorer.exe")]
    first = deployment.client.post("/sentinel/scan").json()
    assert first["status"] == "ok"
    assert first["baseline"] is True
    assert first["findings"] == []

    deployment.process.rows.append(_proc(500, 10, "invoice.exe",
                                         TEMP + r"\invoice.exe"))
    second = deployment.client.post("/sentinel/scan").json()
    assert [finding["rule_id"] for finding in second["findings"]] == [
        "process.temp_executable"]

    events = deployment.client.get("/sentinel/events").json()
    assert events["count"] == 1
    assert events["events"][0]["severity"] == "MEDIUM"

    status = deployment.client.get("/sentinel/status").json()
    assert status["threat_count"] == 1
    assert status["events_by_severity"] == {"MEDIUM": 1}
    assert status["last_scan"]["sources"]["process"]["status"] == "ok"


def test_high_finding_appears_in_incidents_endpoint(tmp_path):
    deployment = Deployment(tmp_path)
    deployment.client.post("/sentinel/scan")
    deployment.process.rows.extend([
        _proc(200, 4, "WINWORD.EXE", r"C:\Program Files\Office\WINWORD.EXE"),
        _proc(201, 200, "powershell.exe", r"C:\Windows\System32\powershell.exe"),
    ])
    result = deployment.client.post("/sentinel/scan").json()
    assert len(result["incidents"]) == 1
    incidents = deployment.client.get("/sentinel/incidents").json()
    assert incidents["count"] == 1
    assert incidents["incidents"][0]["severity"] == "HIGH"
    assert deployment.client.get("/sentinel/status").json()["open_incidents"] == 1


def test_sentinel_allowlist_crud(tmp_path):
    deployment = Deployment(tmp_path)
    created = deployment.client.post("/sentinel/allowlist", json={
        "kind": "process_path", "value": "C:/Tools/Safe.exe", "reason": "owner tool"})
    assert created.status_code == 201
    assert created.json()["entry"]["value"] == r"c:\tools\safe.exe"
    listed = deployment.client.get("/sentinel/allowlist").json()["entries"]
    assert len(listed) == 1
    removed = deployment.client.delete("/sentinel/allowlist", params={
        "kind": "process_path", "value": r"C:\Tools\SAFE.exe"})
    assert removed.json() == {"removed": True}
    assert deployment.client.get("/sentinel/allowlist").json()["entries"] == []


def test_sentinel_allowlist_rejects_unknown_kind(tmp_path):
    deployment = Deployment(tmp_path)
    response = deployment.client.post("/sentinel/allowlist", json={
        "kind": "registry_key", "value": "HKLM\\Run"})
    assert response.status_code == 422


def test_emergency_stop_and_release(tmp_path):
    deployment = Deployment(tmp_path)
    stopped = deployment.client.post("/sentinel/emergency-stop").json()
    assert stopped["automation"] == "stopped"
    assert deployment.client.get("/sentinel/status").json()["automation"] == "stopped"
    released = deployment.client.post("/sentinel/emergency-stop/release").json()
    assert released["automation"] == "active"


def test_concurrent_scan_returns_conflict(tmp_path):
    deployment = Deployment(tmp_path)
    deployment.login.release = threading.Event()
    thread = threading.Thread(target=deployment.engine.scan_once)
    thread.start()
    deadline = time.monotonic() + 5
    while not deployment.engine.scan_running and time.monotonic() < deadline:
        time.sleep(0.01)
    response = deployment.client.post("/sentinel/scan")
    assert response.status_code == 409
    deployment.login.release.set()
    thread.join(timeout=10)


def test_sentinel_connections_endpoint_reports_public_only(tmp_path):
    from brain.sentinel.monitoring.network_monitor import ConnectionInfo

    deployment = Deployment(tmp_path)
    deployment.network.rows = [
        ConnectionInfo("127.0.0.1", 51000, "127.0.0.1", 51001, "ESTABLISHED", 10, "local.exe"),
        ConnectionInfo("127.0.0.1", 51000, "93.184.216.34", 4444, "ESTABLISHED", 11, "chrome.exe"),
    ]
    body = deployment.client.get("/sentinel/connections").json()
    assert body["count"] == 1
    assert body["connections"][0]["remote_address"] == "93.184.216.34"

    deployment.network.rows = []
    deployment.network.snapshot = lambda: (_ for _ in ()).throw(
        MonitorUnavailable("network connections", "access denied"))
    assert deployment.client.get("/sentinel/connections").status_code == 503


def test_sentinel_requires_authentication(tmp_path):
    deployment = Deployment(tmp_path)
    anonymous = TestClient(create_app(
        engine=FakeChatEngine(), settings=deployment.settings,
        sentinel=deployment.engine))
    assert anonymous.get("/sentinel/status").status_code == 401


def test_background_monitoring_scans_at_startup_and_stops_cleanly(tmp_path):
    deployment = Deployment(tmp_path, enabled=True)
    with deployment.client:
        deadline = time.monotonic() + 8
        status = {}
        while time.monotonic() < deadline:
            status = deployment.client.get("/sentinel/status").json()
            if status["last_scan"]:
                break
            time.sleep(0.05)
        assert status["enabled"] is True
        assert status["last_scan"]["sources"]["process"]["status"] == "ok"
    entries = deployment.client.get(
        "/admin/software-log", params={"limit": 20}).json()["entries"]
    summaries = " ".join(entry["summary"] for entry in entries)
    assert "Sentinel monitoring enabled" in summaries
    assert "Sentinel monitoring stopped" in summaries


def _make_high_incident(deployment):
    deployment.client.post("/sentinel/scan")
    deployment.process.rows.extend([
        _proc(200, 4, "WINWORD.EXE", r"C:\Program Files\Office\WINWORD.EXE"),
        _proc(201, 200, "powershell.exe", r"C:\Windows\System32\powershell.exe"),
    ])
    return deployment.client.post("/sentinel/scan").json()


def test_notifications_appear_after_high_incident_and_mark_read(tmp_path):
    deployment = Deployment(tmp_path)
    _make_high_incident(deployment)
    body = deployment.client.get("/sentinel/notifications").json()
    assert body["count"] == 1
    item = body["notifications"][0]
    assert item["severity"] == "HIGH"
    assert item["read"] is False
    assert deployment.client.get("/sentinel/status").json()["unread_notifications"] == 1

    marked = deployment.client.post("/sentinel/notifications/read",
                                    json={"ids": [item["id"]]}).json()
    assert marked == {"marked": 1}
    assert deployment.client.get(
        "/sentinel/notifications", params={"unread_only": True}).json()["count"] == 0


def test_report_endpoint_returns_counts_and_markdown(tmp_path):
    deployment = Deployment(tmp_path)
    _make_high_incident(deployment)
    body = deployment.client.get("/sentinel/report").json()
    report = body["report"]
    assert report["total_findings"] == 1
    assert report["events_by_severity"] == {"HIGH": 1}
    assert report["open_incidents"] == 1
    assert "# Diya Sentinel security report" in body["markdown"]
    assert "HIGH" in body["markdown"]


def test_report_endpoint_rejects_bad_day(tmp_path):
    deployment = Deployment(tmp_path)
    response = deployment.client.get("/sentinel/report", params={"day": "yesterday"})
    assert response.status_code == 422


def _action_calls():
    calls = []
    return calls, {
        "terminate_process": lambda target: calls.append(target) or {"terminated": True},
        "quarantine_file": lambda target: calls.append(target) or {"quarantined": True},
        "preserve_evidence": lambda target: calls.append(target) or {"preserved": True},
        "block_remote_ip": lambda target: calls.append(target) or {"blocked": True},
        "restore_file": lambda target: calls.append(target) or {"restored": True},
    }


def test_protection_level_roundtrip_and_validation(tmp_path):
    deployment = Deployment(tmp_path)
    assert deployment.client.get("/sentinel/status").json()["protection_level"] == "guardian"
    changed = deployment.client.post("/sentinel/protection-level",
                                     json={"level": "active_defense"})
    assert changed.status_code == 200
    assert changed.json()["level"] == "active_defense"
    assert deployment.client.get("/sentinel/status").json()["protection_level"] == "active_defense"
    assert deployment.client.post("/sentinel/protection-level",
                                  json={"level": "yolo"}).status_code == 422


def test_action_approval_execute_and_emergency_stop(tmp_path):
    calls, backends = _action_calls()
    deployment = Deployment(tmp_path, backends=backends)
    deployment.client.post("/sentinel/protection-level", json={"level": "active_defense"})
    _make_high_incident(deployment)

    listed = deployment.client.get("/sentinel/actions").json()
    assert listed["count"] == 1
    action = listed["actions"][0]
    assert action["kind"] == "terminate_process"
    assert action["target"] == "201"

    early = deployment.client.post(f"/sentinel/actions/{action['id']}/execute")
    assert early.status_code == 409
    assert calls == []

    approved = deployment.client.post(f"/sentinel/actions/{action['id']}/approve")
    assert approved.json()["action"]["status"] == "approved"

    stopped = deployment.client.post("/sentinel/emergency-stop")
    assert stopped.status_code == 200
    blocked = deployment.client.post(f"/sentinel/actions/{action['id']}/execute")
    assert blocked.status_code == 409
    assert "emergency stop" in blocked.json()["detail"].casefold()

    deployment.client.post("/sentinel/emergency-stop/release")
    executed = deployment.client.post(f"/sentinel/actions/{action['id']}/execute")
    assert executed.status_code == 200
    assert executed.json()["action"]["status"] == "executed"
    assert calls == ["201"]

    entries = deployment.client.get(
        "/admin/software-log", params={"limit": 20}).json()["entries"]
    summaries = " ".join(entry["summary"] for entry in entries)
    assert "action" in summaries.casefold()


def test_deny_action_endpoint(tmp_path):
    calls, backends = _action_calls()
    deployment = Deployment(tmp_path, backends=backends)
    deployment.client.post("/sentinel/protection-level", json={"level": "active_defense"})
    _make_high_incident(deployment)
    action_id = deployment.client.get("/sentinel/actions").json()["actions"][0]["id"]
    denied = deployment.client.post(f"/sentinel/actions/{action_id}/deny")
    assert denied.json()["action"]["status"] == "denied"
    assert deployment.client.post(
        f"/sentinel/actions/{action_id}/execute").status_code == 409
    assert calls == []


class FakeCompleted:
    def __init__(self, stdout="", returncode=0):
        self.stdout = stdout
        self.stderr = ""
        self.returncode = returncode


def test_assessment_endpoint_runs_authorized_scan_and_persists(tmp_path):
    deployment = Deployment(
        tmp_path, assessment_runner=lambda argv, timeout: FakeCompleted(
            "22/tcp open ssh\n443/tcp open https\n"))
    created = deployment.client.post("/sentinel/assessments", json={
        "tool": "nmap", "target": "127.0.0.1", "authorized": True})
    assert created.status_code == 200
    record = created.json()["assessment"]
    assert record["status"] == "ok"
    assert [finding["port"] for finding in record["findings"]] == [22, 443]

    listed = deployment.client.get("/sentinel/assessments").json()
    assert listed["count"] == 1
    fetched = deployment.client.get(f"/sentinel/assessments/{record['id']}").json()
    assert fetched["assessment"]["tool"] == "nmap"
    entries = deployment.client.get(
        "/admin/software-log", params={"limit": 20}).json()["entries"]
    assert any("assessment" in entry["summary"].casefold() for entry in entries)


def test_assessment_endpoint_requires_authorization_and_scope(tmp_path):
    deployment = Deployment(
        tmp_path, assessment_runner=lambda argv, timeout: FakeCompleted())
    unauthorized = deployment.client.post("/sentinel/assessments", json={
        "tool": "nmap", "target": "127.0.0.1", "authorized": False})
    assert unauthorized.status_code == 422
    public = deployment.client.post("/sentinel/assessments", json={
        "tool": "nmap", "target": "93.184.216.34", "authorized": True})
    assert public.status_code == 422
    unknown = deployment.client.post("/sentinel/assessments", json={
        "tool": "metasploit", "target": "127.0.0.1", "authorized": True})
    assert unknown.status_code == 422
    missing = deployment.client.get(
        "/sentinel/assessments/does-not-exist")
    assert missing.status_code == 404


def _make_temp_finding(deployment):
    deployment.client.post("/sentinel/scan")
    deployment.process.rows.extend([
        _proc(10, 4, "explorer.exe", r"C:\Windows\explorer.exe"),
        _proc(500, 10, "invoice.exe", TEMP + r"\invoice.exe"),
    ])
    result = deployment.client.post("/sentinel/scan").json()
    assert [finding["rule_id"] for finding in result["findings"]] == [
        "process.temp_executable"]
    return result["findings"][0]


def test_finding_status_validates_event_and_status(tmp_path):
    deployment = Deployment(tmp_path)
    missing = deployment.client.post("/sentinel/events/nope/status",
                                     json={"status": "dismissed"})
    assert missing.status_code == 404
    finding = _make_temp_finding(deployment)
    bad = deployment.client.post(f"/sentinel/events/{finding['id']}/status",
                                 json={"status": "benign"})
    assert bad.status_code == 422


def test_learning_flow_from_dismissals_to_exact_exception(tmp_path):
    deployment = Deployment(tmp_path)
    finding = _make_temp_finding(deployment)
    for _ in range(2):
        dismissed = deployment.client.post(
            f"/sentinel/events/{finding['id']}/status",
            json={"status": "dismissed"})
        assert dismissed.status_code == 200
    assert deployment.client.get("/sentinel/learning").json()["suggestions"] == []

    deployment.client.post(f"/sentinel/events/{finding['id']}/status",
                           json={"status": "false_positive"})
    suggestions = deployment.client.get("/sentinel/learning").json()["suggestions"]
    assert len(suggestions) == 1
    assert suggestions[0]["dismissal_count"] == 3
    key = suggestions[0]["dedupe_key"]

    events = deployment.client.get("/sentinel/events").json()["events"]
    assert events[0]["status"] == "false_positive"

    accepted = deployment.client.post("/sentinel/learning/accept",
                                      json={"dedupe_key": key})
    assert accepted.status_code == 200
    assert accepted.json()["entry"]["kind"] == "finding"
    assert accepted.json()["entry"]["value"] == key
    assert deployment.client.get("/sentinel/learning").json()["suggestions"] == []

    deployment.process.rows.append(_proc(501, 10, "invoice2.exe",
                                         TEMP + r"\invoice.exe"))
    scan = deployment.client.post("/sentinel/scan").json()
    assert scan["findings"] == []
    assert scan["learned_suppressed"] == 1

    removed = deployment.client.delete("/sentinel/allowlist", params={
        "kind": "finding", "value": key})
    assert removed.json() == {"removed": True}
    restored = deployment.client.get("/sentinel/learning").json()["suggestions"]
    assert [row["dedupe_key"] for row in restored] == [key]

    entries = deployment.client.get(
        "/admin/software-log", params={"limit": 20}).json()["entries"]
    assert any("Learning suggestion accepted" in entry["summary"] for entry in entries)


def test_learning_ignore_snoozes_the_suggestion(tmp_path):
    deployment = Deployment(tmp_path)
    finding = _make_temp_finding(deployment)
    for _ in range(3):
        deployment.client.post(f"/sentinel/events/{finding['id']}/status",
                               json={"status": "dismissed"})
    key = deployment.client.get(
        "/sentinel/learning").json()["suggestions"][0]["dedupe_key"]
    ignored = deployment.client.post("/sentinel/learning/ignore",
                                     json={"dedupe_key": key})
    assert ignored.status_code == 200
    assert ignored.json()["ignored_until"]
    assert deployment.client.get("/sentinel/learning").json()["suggestions"] == []


def test_learning_endpoints_reject_unknown_keys(tmp_path):
    deployment = Deployment(tmp_path)
    for path in ("/sentinel/learning/accept", "/sentinel/learning/ignore"):
        response = deployment.client.post(path,
                                          json={"dedupe_key": "process.none:x"})
        assert response.status_code == 422
