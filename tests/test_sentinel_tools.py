import base64

import pytest
from fastapi.testclient import TestClient

from brain.api import _is_sentinel_question, create_app
from brain.config import Settings
from brain.conversational_agent import AgentReply, ConversationalAgent
from brain.sentinel import tools as sentinel_tools
from brain.sentinel.engine import SentinelEngine
from brain.sentinel.monitoring.network_monitor import ConnectionInfo
from brain.sentinel.monitoring.process_monitor import ProcessInfo
from brain.sentinel.store import SentinelStore
from brain.tool_registry import (
    ToolError, ToolPermission, ToolRegistry, build_app_tool_registry,
)

from conftest import TEST_ADMIN_PASSWORD

EXPECTED_TOOLS = {
    "sentinel.status", "sentinel.findings", "sentinel.incidents",
    "sentinel.connections", "sentinel.report", "sentinel.actions",
    "sentinel.scan",
}


class FakeChatEngine:
    def chunk_count(self):
        return 0


class FakeProcessMonitor:
    def __init__(self):
        self.rows = []

    def snapshot(self):
        return list(self.rows)


class FakeNetworkMonitor:
    def __init__(self, rows=None):
        self.rows = rows or []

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
    def recent(self):
        return []


class FakeGmail:
    def search(self, query, limit):
        return []

    def calendar_events(self, days=7, limit=50):
        return []


def _proc(pid, ppid, name, exe):
    return ProcessInfo(pid=pid, ppid=ppid, name=name, exe=exe,
                       cmdline=exe, username="KAMAL\\kamal")


def _conn(remote_address, remote_port, status="ESTABLISHED", process="chrome.exe"):
    return ConnectionInfo(local_address="127.0.0.1", local_port=51000,
                          remote_address=remote_address, remote_port=remote_port,
                          status=status, pid=4242, process=process)


def _engine(tmp_path, connections=None):
    settings = Settings(
        raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
        admin_password=TEST_ADMIN_PASSWORD, sentinel_dir=tmp_path / "sentinel",
        sentinel_enabled=False, tts_engine="off", stt_engine="off",
        voice_warmup=False)
    store = SentinelStore(settings.sentinel_dir)
    process = FakeProcessMonitor()
    engine = SentinelEngine(
        store, process_monitor=process,
        network_monitor=FakeNetworkMonitor(connections),
        persistence_monitor=FakePersistenceMonitor(),
        login_monitor=FakeLoginMonitor())
    return settings, engine, process


def _client(settings, engine):
    client = TestClient(create_app(
        engine=FakeChatEngine(), settings=settings, sentinel=engine))
    token = base64.b64encode(
        f"{settings.admin_username}:{TEST_ADMIN_PASSWORD}".encode()).decode()
    client.headers["Authorization"] = f"Basic {token}"
    return client


def _seed_medium_finding(engine, process):
    process.rows = [_proc(10, 4, "explorer.exe", r"C:\Windows\explorer.exe")]
    engine.scan_once()
    process.rows.append(_proc(500, 10, "invoice.exe", r"C:\Windows\Temp\invoice.exe"))
    return engine.scan_once()


def _registry(engine):
    registry = ToolRegistry()
    sentinel_tools.register_sentinel_tools(registry, engine)
    return registry


def test_sentinel_tools_register_as_read_only(tmp_path):
    _settings, engine, _process = _engine(tmp_path)
    registry = _registry(engine)
    names = {tool.name for tool in registry.list()}
    assert EXPECTED_TOOLS <= names
    for name in EXPECTED_TOOLS:
        assert registry.get(name).permission is ToolPermission.READ_ONLY


def test_build_app_registry_includes_sentinel_tools(tmp_path):
    _settings, engine, _process = _engine(tmp_path)
    registry = build_app_tool_registry(
        browser_handler=lambda query: None, gmail=FakeGmail(),
        news_handler=lambda query: "", sentinel=engine)
    names = {tool.name for tool in registry.list()}
    assert EXPECTED_TOOLS <= names
    assert "sentinel.status" not in {
        tool.name for tool in build_app_tool_registry(
            browser_handler=lambda query: None, gmail=FakeGmail(),
            news_handler=lambda query: "").list()}


def test_status_tool_reports_detection_state(tmp_path):
    _settings, engine, _process = _engine(tmp_path)
    status = _registry(engine).execute("sentinel.status", {})
    assert status["enabled"] is False
    assert status["protection_level"] == "guardian"
    assert status["automation"] == "active"
    assert status["threat_count"] == 0
    assert status["open_incidents"] == 0
    assert status["unread_notifications"] == 0
    assert status["last_scan"] is None


def test_scan_and_findings_tools_report_detected_process(tmp_path):
    _settings, engine, process = _engine(tmp_path)
    registry = _registry(engine)
    first = registry.execute("sentinel.scan", {})
    assert first["status"] == "ok"
    assert first["baseline"] is True

    process.rows.append(_proc(500, 10, "invoice.exe", r"C:\Windows\Temp\invoice.exe"))
    second = registry.execute("sentinel.scan", {})
    assert [finding["rule_id"] for finding in second["findings"]] == [
        "process.temp_executable"]

    findings = registry.execute("sentinel.findings", {"limit": 10})
    assert findings["count"] == 1
    assert findings["findings"][0]["severity"] == "MEDIUM"
    assert findings["findings"][0]["verified"] is False

    high_only = registry.execute("sentinel.findings", {"min_severity": "HIGH"})
    assert high_only["findings"] == []


def test_findings_tool_rejects_unknown_severity(tmp_path):
    _settings, engine, _process = _engine(tmp_path)
    with pytest.raises(ToolError, match="Unknown severity"):
        _registry(engine).execute("sentinel.findings", {"min_severity": "SEVERE"})


def test_connections_tool_reports_only_public_established(tmp_path):
    _settings, engine, _process = _engine(tmp_path, connections=[
        _conn("127.0.0.1", 51000),
        _conn("93.184.216.34", 4444),
        _conn("93.184.216.34", 443),
        _conn("93.184.216.35", 443, status="LISTEN"),
    ])
    body = _registry(engine).execute("sentinel.connections", {})
    assert body["count"] == 2
    assert {row["remote_address"] for row in body["connections"]} == {"93.184.216.34"}


def test_report_tool_returns_markdown(tmp_path):
    _settings, engine, process = _engine(tmp_path)
    _seed_medium_finding(engine, process)
    body = _registry(engine).execute("sentinel.report", {})
    assert body["report"]["total_findings"] == 1
    assert "# Diya Sentinel security report" in body["markdown"]


def test_actions_tool_lists_proposed_actions(tmp_path):
    _settings, engine, process = _engine(tmp_path)
    engine.set_protection_level("active_defense")
    engine.scan_once()
    process.rows = [
        _proc(200, 4, "WINWORD.EXE", r"C:\Program Files\Office\WINWORD.EXE"),
        _proc(201, 200, "powershell.exe", r"C:\Windows\System32\powershell.exe"),
    ]
    engine.scan_once()
    body = _registry(engine).execute("sentinel.actions", {"status": "proposed"})
    assert body["count"] == 1
    assert body["actions"][0]["kind"] == "terminate_process"


@pytest.mark.parametrize("question", [
    "is my laptop safe?",
    "check my network connections",
    "am i being hacked",
    "show the sentinel status",
    "any security alerts today",
    "run a security scan of this pc",
])
def test_sentinel_questions_are_routed_locally(question):
    assert _is_sentinel_question(question) is True


@pytest.mark.parametrize("question", [
    "hello",
    "what is a threat actor?",
    "how do I learn penetration testing?",
    "summarize the latest AI news",
    "write a python web scraper",
])
def test_non_sentinel_questions_are_not_routed(question):
    assert _is_sentinel_question(question) is False


def test_tools_endpoint_lists_sentinel_tools(tmp_path):
    settings, engine, _process = _engine(tmp_path)
    tools = {row["name"]: row for row in
             _client(settings, engine).get("/tools").json()["tools"]}
    assert tools["sentinel.connections"]["permission"] == "read_only"
    assert tools["sentinel.scan"]["permission"] == "read_only"


def test_stream_chat_routes_sentinel_question(tmp_path, monkeypatch):
    settings, engine, _process = _engine(tmp_path)
    monkeypatch.setattr(ConversationalAgent, "run",
                        lambda self, *args, **kwargs: None)
    with _client(settings, engine).stream(
            "POST", "/query/stream", json={"question": "show the sentinel status"}) as response:
        assert response.status_code == 200
        text = "".join(response.iter_text())
    assert "Reviewing local Sentinel telemetry" in text
    assert "Sentinel monitoring is off" in text


def test_chat_runs_one_scan_when_explicitly_requested(tmp_path, monkeypatch):
    settings, engine, _process = _engine(tmp_path)
    monkeypatch.setattr(ConversationalAgent, "run",
                        lambda self, *args, **kwargs: None)
    response = _client(settings, engine).post(
        "/query", json={"question": "run a security scan of this pc"})
    assert response.status_code == 200
    body = response.json()
    assert "read-only Sentinel scan" in body["answer"]
    assert body["timing"]["tokens"] == 0
    assert engine.last_scan is not None


def test_chat_falls_back_to_deterministic_brief(tmp_path, monkeypatch):
    settings, engine, process = _engine(tmp_path)
    _seed_medium_finding(engine, process)
    monkeypatch.setattr(ConversationalAgent, "run",
                        lambda self, *args, **kwargs: None)
    response = _client(settings, engine).post(
        "/query", json={"question": "why does sentinel flag scheduled tasks?"})
    assert response.status_code == 200
    body = response.json()
    assert "Sentinel" in body["answer"]
    assert "MEDIUM" in body["answer"]
    assert body["agent"]["tool_calls"] == []


def test_chat_uses_sentinel_tool_loop_when_available(tmp_path, monkeypatch):
    settings, engine, _process = _engine(tmp_path)
    seen = {}

    def fake_run(self, messages, tool_names, **kwargs):
        seen["tools"] = tuple(tool_names)
        return AgentReply("Sentinel is idle; no findings yet.",
                          ("sentinel.status",))

    monkeypatch.setattr(ConversationalAgent, "run", fake_run)
    response = _client(settings, engine).post(
        "/query", json={"question": "show the sentinel status"})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Sentinel is idle; no findings yet."
    assert "sentinel.status" in seen["tools"]
    assert body["agent"]["tool_calls"] == ["sentinel.status"]
