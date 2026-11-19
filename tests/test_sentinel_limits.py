"""Performance guards: Sentinel tool payloads and summaries stay bounded."""
from __future__ import annotations

from brain.config import Settings
from brain.sentinel import tools as sentinel_tools
from brain.sentinel.engine import SentinelEngine
from brain.sentinel.monitoring.network_monitor import ConnectionInfo
from brain.sentinel.store import SentinelStore

from conftest import TEST_ADMIN_PASSWORD


class FakeProcessMonitor:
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


class FakeNetworkMonitor:
    def __init__(self, rows=None):
        self.rows = rows or []

    def snapshot(self):
        return list(self.rows)


def _engine(tmp_path, connections=None):
    settings = Settings(
        raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
        admin_password=TEST_ADMIN_PASSWORD, sentinel_dir=tmp_path / "sentinel",
        sentinel_enabled=False, tts_engine="off", stt_engine="off",
        voice_warmup=False)
    return SentinelEngine(
        SentinelStore(settings.sentinel_dir),
        process_monitor=FakeProcessMonitor(),
        network_monitor=FakeNetworkMonitor(connections),
        persistence_monitor=FakePersistenceMonitor(),
        login_monitor=FakeLoginMonitor())


def _finding(index, severity="HIGH"):
    return {
        "id": f"f{index}", "created_at": f"2026-11-19T09:{index % 60:02d}:00+00:00",
        "severity": severity, "category": "test", "rule_id": f"test.rule{index}",
        "title": f"Test finding {index}", "subject": f"subject-{index}",
        "confidence": 0.7, "verified": False, "status": "open",
    }


def _conn(address, port, process="chrome.exe"):
    return ConnectionInfo(local_address="127.0.0.1", local_port=51000,
                          remote_address=address, remote_port=port,
                          status="ESTABLISHED", pid=4242, process=process)


def test_status_summary_reads_a_bounded_event_window(tmp_path):
    engine = _engine(tmp_path)
    for index in range(1200):
        engine.store.append_event(_finding(index))
    status = sentinel_tools.status_summary(engine)
    assert status["threat_count"] == 1000


def test_findings_tool_clamps_limit_to_a_small_window(tmp_path):
    engine = _engine(tmp_path)
    for index in range(150):
        engine.store.append_event(_finding(index))

    huge = sentinel_tools.recent_findings(engine, limit=100_000)
    tiny = sentinel_tools.recent_findings(engine, limit=0)
    bogus = sentinel_tools.recent_findings(engine, limit="not-a-number")

    assert huge["count"] == 100
    assert len(huge["findings"]) == 100
    assert tiny["count"] == 1
    assert bogus["count"] == 20
    assert set(huge["findings"][0]) == set(sentinel_tools._FINDING_FIELDS)


def test_incidents_and_actions_tools_cap_their_rows(tmp_path):
    engine = _engine(tmp_path)

    incidents = sentinel_tools.open_incidents(engine, limit=10_000)
    actions = sentinel_tools.pending_actions(engine)

    assert incidents["count"] <= 50
    assert actions["count"] <= 20


def test_public_connections_never_exceed_the_row_cap(tmp_path):
    rows = [_conn(f"8.8.{index // 200}.{index % 200 + 1}", 443 + index)
            for index in range(40)]
    rows.append(_conn("10.0.0.5", 445, process="explorer.exe"))
    engine = _engine(tmp_path, connections=rows)

    result = sentinel_tools.public_connections(engine)

    assert result["count"] == 40
    assert result["truncated"] is True
    assert len(result["connections"]) == sentinel_tools.MAX_ROWS
    assert all(c["remote_address"] != "10.0.0.5"
               for c in result["connections"])


def test_brief_stays_short_with_a_large_history(tmp_path):
    engine = _engine(tmp_path)
    for index in range(500):
        engine.store.append_event(_finding(index))

    text = sentinel_tools.brief(engine)

    assert text.count("\n- ") == 3
    assert len(text) <= 800
    assert "not proof of compromise" in text
