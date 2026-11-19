import json
from pathlib import Path

import pytest

from brain.sentinel.engine import SentinelEngine
from brain.sentinel.monitoring.process_monitor import ProcessInfo
from brain.sentinel.scanning.assessments import AssessmentManager, ScopeError
from brain.sentinel.scanning.scope import validate_host_target, validate_path_target
from brain.sentinel.scanning.tools import (
    parse_nmap,
    parse_semgrep,
    parse_trivy,
    parse_yara,
    run_tool,
)
from brain.sentinel.store import SentinelStore


class FakeProcessMonitor:
    def snapshot(self):
        return []


class FakeNetworkMonitor:
    def snapshot(self):
        return []


class FakePersistenceMonitor:
    def autoruns(self):
        return []

    def services(self):
        return []

    def scheduled_tasks(self):
        return []


class FakeLoginMonitor:
    def recent(self):
        return []


class FakeCompleted:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def test_scope_allows_loopback_and_allowlisted_hosts():
    assert validate_host_target("127.0.0.1", allowlist=lambda k, v: False) == "127.0.0.1"
    assert validate_host_target("localhost", allowlist=lambda k, v: False) == "localhost"
    assert validate_host_target(
        "10.0.0.5", allowlist=lambda kind, value: kind == "scan_host") == "10.0.0.5"


def test_scope_refuses_public_and_scheme_targets():
    with pytest.raises(ScopeError, match="allowlist"):
        validate_host_target("93.184.216.34", allowlist=lambda k, v: False)
    with pytest.raises(ScopeError, match="host"):
        validate_host_target("http://example.com", allowlist=lambda k, v: True)
    with pytest.raises(ScopeError, match="host"):
        validate_host_target("10.0.0.5:8080", allowlist=lambda k, v: True)


def test_scope_path_target_requires_existing_local_path(tmp_path):
    target = tmp_path / "app.py"
    target.write_text("print('x')", encoding="utf-8")
    assert validate_path_target(str(target)) == str(target.resolve())
    with pytest.raises(ScopeError, match="does not exist"):
        validate_path_target(str(tmp_path / "missing"))


def test_missing_tool_is_reported_not_bypassed(monkeypatch):
    import brain.sentinel.scanning.tools as tools_module
    monkeypatch.setattr(tools_module.shutil, "which", lambda name: None)
    result = run_tool("nmap", "127.0.0.1")
    assert result["status"] == "missing"
    assert "nmap" in result["detail"]
    assert result["findings"] == []


def test_nmap_output_is_parsed(monkeypatch):
    import brain.sentinel.scanning.tools as tools_module
    monkeypatch.setattr(tools_module.shutil, "which", lambda name: f"C:/tools/{name}.exe")
    sample = (
        "Starting Nmap\n"
        "PORT     STATE SERVICE\n"
        "22/tcp   open  ssh\n"
        "445/tcp  open  microsoft-ds\n"
        "8080/tcp open  http-proxy\n"
        "Nmap done\n")
    result = run_tool("nmap", "127.0.0.1",
                      runner=lambda argv, timeout: FakeCompleted(sample))
    assert result["status"] == "ok"
    assert [finding["port"] for finding in result["findings"]] == [22, 445, 8080]
    assert all(finding["severity"] == "INFO" for finding in result["findings"])


def test_tool_failure_is_reported_loudly(monkeypatch):
    import brain.sentinel.scanning.tools as tools_module
    monkeypatch.setattr(tools_module.shutil, "which", lambda name: "C:/tools/x.exe")
    result = run_tool("nmap", "127.0.0.1",
                      runner=lambda argv, timeout: FakeCompleted("", "no route", 2))
    assert result["status"] == "error"
    assert "no route" in result["detail"]


def test_semgrep_requires_local_config(tmp_path):
    target = tmp_path / "app.py"
    target.write_text("x = 1", encoding="utf-8")
    result = run_tool("semgrep", str(target))
    assert result["status"] == "error"
    assert "config" in result["detail"]


def test_semgrep_json_is_parsed(tmp_path):
    target = tmp_path / "app.py"
    target.write_text("x = 1", encoding="utf-8")
    config = tmp_path / "rules.yml"
    config.write_text("rules: []", encoding="utf-8")
    payload = json.dumps({"results": [{
        "check_id": "rules.sql-injection", "path": str(target),
        "start": {"line": 3},
        "extra": {"severity": "ERROR", "message": "SQL built by concatenation"}}]})
    result = run_tool("semgrep", str(target), config=str(config),
                      runner=lambda argv, timeout: FakeCompleted(payload))
    assert result["status"] == "ok"
    finding = result["findings"][0]
    assert finding["rule"] == "rules.sql-injection"
    assert finding["line"] == 3
    assert finding["severity"] == "HIGH"


def test_trivy_and_yara_parsers():
    trivy = json.dumps({"Results": [{"Vulnerabilities": [{
        "VulnerabilityID": "CVE-2026-0001", "PkgName": "openssl",
        "Severity": "CRITICAL", "InstalledVersion": "1.0", "FixedVersion": "1.1"}]}]})
    parsed = parse_trivy(trivy)
    assert parsed[0]["id"] == "CVE-2026-0001"
    assert parsed[0]["severity"] == "CRITICAL"
    yara = "evil_rule C:\\tmp\\sample.exe\nother_rule C:\\tmp\\b.txt\n"
    matches = parse_yara(yara)
    assert [match["rule"] for match in matches] == ["evil_rule", "other_rule"]
    assert matches[0]["verified"] is True
    nmap = parse_nmap("80/tcp open http\n")
    assert nmap[0]["port"] == 80


def test_assessment_requires_authorization_and_persists(tmp_path):
    store = SentinelStore(tmp_path)
    manager = AssessmentManager(store, runner=lambda argv, timeout: FakeCompleted(
        "22/tcp open ssh\n"))
    with pytest.raises(ScopeError, match="authorization"):
        manager.run(tool="nmap", target="127.0.0.1", authorized=False)
    record = manager.run(tool="nmap", target="127.0.0.1", authorized=True)
    assert record["status"] == "ok"
    assert record["findings"][0]["port"] == 22
    reopened = SentinelStore(tmp_path)
    rows = reopened.assessments()
    assert rows[0]["id"] == record["id"]


def test_assessment_refuses_public_target(tmp_path):
    manager = AssessmentManager(SentinelStore(tmp_path),
                                runner=lambda argv, timeout: FakeCompleted())
    with pytest.raises(ScopeError):
        manager.run(tool="nmap", target="93.184.216.34", authorized=True)


def test_assessment_store_rejects_corrupt_file(tmp_path):
    store = SentinelStore(tmp_path)
    tmp_path.mkdir(exist_ok=True)
    store.assessment_path.write_text("{broken", encoding="utf-8")
    with pytest.raises(RuntimeError, match="assessments"):
        store.assessments()


def test_engine_owns_assessment_manager(tmp_path):
    engine = SentinelEngine(
        SentinelStore(tmp_path), process_monitor=FakeProcessMonitor(),
        network_monitor=FakeNetworkMonitor(),
        persistence_monitor=FakePersistenceMonitor(),
        login_monitor=FakeLoginMonitor(),
        assessment_runner=lambda argv, timeout: FakeCompleted("443/tcp open https\n"))
    record = engine.assessments.run(tool="nmap", target="localhost", authorized=True)
    assert record["status"] == "ok"
    assert record["findings"][0]["port"] == 443


def test_zap_reports_clear_requirement():
    result = run_tool("zap", "127.0.0.1")
    assert result["status"] in {"missing", "error"}
    assert "zap" in result["detail"].casefold()
