import json
from datetime import datetime, timedelta, timezone

import pytest

from brain.sentinel.engine import SentinelEngine
from brain.sentinel.monitoring.process_monitor import ProcessInfo
from brain.sentinel.store import SentinelStore

from conftest import TEST_ADMIN_PASSWORD  # noqa: F401 - conftest isolation

NOW = datetime(2026, 11, 19, 9, 0, tzinfo=timezone.utc)
TEMP = r"C:\Users\owner\AppData\Local\Temp"


class FakeProcessMonitor:
    def __init__(self, rows=None):
        self.rows = rows or []

    def snapshot(self):
        return list(self.rows)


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


def _proc(pid, ppid, name, exe):
    return ProcessInfo(pid=pid, ppid=ppid, name=name, exe=exe,
                       cmdline=exe, username=r"KAMAL\kamal")


def _engine(store, process):
    return SentinelEngine(
        store, process_monitor=process,
        network_monitor=FakeNetworkMonitor(),
        persistence_monitor=FakePersistenceMonitor(),
        login_monitor=FakeLoginMonitor(),
        clock=lambda: NOW)


def test_store_persists_notifications_across_instances(tmp_path):
    store = SentinelStore(tmp_path)
    created = store.add_notification(
        "HIGH", "HIGH process incident", "office child shell spawned",
        finding_ids=["f1"], incident_id="i1")
    assert created["read"] is False
    reopened = SentinelStore(tmp_path)
    rows = reopened.notifications()
    assert [row["title"] for row in rows] == ["HIGH process incident"]
    assert rows[0]["incident_id"] == "i1"
    assert reopened.unread_notification_count() == 1


def test_store_marks_notifications_read_by_id_or_all(tmp_path):
    store = SentinelStore(tmp_path)
    first = store.add_notification("HIGH", "one", "msg")
    store.add_notification("CRITICAL", "two", "msg")
    assert store.mark_notifications_read([first["id"]]) == 1
    assert store.unread_notification_count() == 1
    assert store.mark_notifications_read() == 1
    assert store.unread_notification_count() == 0
    assert store.notifications(unread_only=True) == []


def test_store_caps_notification_history_newest_first(tmp_path):
    store = SentinelStore(tmp_path, max_bytes=5 * 1024 * 1024)
    for index in range(210):
        store.add_notification("LOW", f"n{index}", "msg")
    rows = store.notifications(limit=500)
    assert len(rows) == 200
    assert rows[0]["title"] == "n209"


def test_store_rejects_unreadable_notifications_loudly(tmp_path):
    store = SentinelStore(tmp_path)
    tmp_path.mkdir(exist_ok=True)
    store.notification_path.write_text("{broken", encoding="utf-8")
    with pytest.raises(RuntimeError, match="notifications"):
        store.notifications()


def test_scan_notifies_once_per_high_incident(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor()
    engine = _engine(store, process)
    engine.scan_once(now=NOW)

    process.rows.extend([
        _proc(200, 4, "WINWORD.EXE", r"C:\Program Files\Office\WINWORD.EXE"),
        _proc(201, 200, "powershell.exe", r"C:\Windows\System32\powershell.exe"),
    ])
    first = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert len(first["incidents"]) == 1
    rows = store.notifications()
    assert len(rows) == 1
    assert rows[0]["severity"] == "HIGH"
    assert "office_child_shell" in rows[0]["message"]

    engine.scan_once(now=NOW + timedelta(seconds=30))
    assert len(store.notifications()) == 1


def test_medium_findings_do_not_notify(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor([_proc(10, 4, "explorer.exe", r"C:\Windows\explorer.exe")])
    engine = _engine(store, process)
    engine.scan_once(now=NOW)
    process.rows.append(_proc(500, 10, "invoice.exe", TEMP + r"\invoice.exe"))
    result = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert [finding["rule_id"] for finding in result["findings"]] == [
        "process.temp_executable"]
    assert store.notifications() == []
