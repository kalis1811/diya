import json
from datetime import datetime, timedelta, timezone

import pytest

from brain.sentinel import learning
from brain.sentinel.engine import SentinelEngine
from brain.sentinel.models import Finding, Severity
from brain.sentinel.store import SentinelStore

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)
TEMP = r"C:\Users\owner\AppData\Local\Temp"
KEY = f"process.temp_executable:{TEMP}\\invoice.exe".casefold()


def _finding(subject=TEMP + r"\invoice.exe"):
    return Finding(rule_id="process.temp_executable", category="process",
                   severity=Severity.MEDIUM, confidence=0.6,
                   title="Executable launched from a temporary download location",
                   subject=subject, evidence={"pid": 500},
                   recommendation="Review.", created_at=NOW.isoformat(timespec="seconds"))


def _dismiss(store, count=3, start=NOW, subject=TEMP + r"\invoice.exe"):
    event = store.append_event(_finding(subject))
    pattern = None
    for index in range(count):
        pattern = store.set_finding_status(
            event, "dismissed", now=start + timedelta(minutes=index))
    return event, pattern


class FakeProcessMonitor:
    def __init__(self, rows):
        self.rows = rows

    def snapshot(self):
        return list(self.rows)


class FakeEmptyMonitor:
    def snapshot(self):
        return []

    def autoruns(self):
        return []

    def services(self):
        return []

    def scheduled_tasks(self):
        return []

    def recent(self):
        return []


def _proc(pid, exe):
    from brain.sentinel.monitoring.process_monitor import ProcessInfo
    return ProcessInfo(pid=pid, ppid=1, name=exe.rsplit("\\", 1)[-1],
                       exe=exe, cmdline=exe, username="KAMAL\\kamal")


def _engine(store, process, clock=None):
    empty = FakeEmptyMonitor()
    return SentinelEngine(store, process_monitor=process,
                          network_monitor=empty, persistence_monitor=empty,
                          login_monitor=empty,
                          clock=clock or (lambda: NOW))


def test_set_finding_status_rejects_unknown_status(tmp_path):
    store = SentinelStore(tmp_path)
    event = store.append_event(_finding())
    with pytest.raises(ValueError):
        store.set_finding_status(event, "benign")


def test_three_dismissals_propose_an_exact_suggestion(tmp_path):
    store = SentinelStore(tmp_path)
    _dismiss(store, count=2)
    assert learning.suggestions(store, now=NOW) == []
    _dismiss(store, count=1, start=NOW + timedelta(minutes=10))
    rows = learning.suggestions(store, now=NOW + timedelta(minutes=10))
    assert len(rows) == 1
    assert rows[0]["dedupe_key"] == KEY
    assert rows[0]["dismissal_count"] == 3
    assert rows[0]["rule_id"] == "process.temp_executable"


def test_confirmed_status_resets_the_dismissal_streak(tmp_path):
    store = SentinelStore(tmp_path)
    event, _pattern = _dismiss(store, count=2)
    store.set_finding_status(event, "investigating", now=NOW)
    _dismiss(store, count=2, start=NOW + timedelta(minutes=5))
    assert learning.suggestions(store, now=NOW) == []


def test_events_listing_overlays_the_learned_status(tmp_path):
    store = SentinelStore(tmp_path)
    event, _pattern = _dismiss(store, count=1)
    rows = store.events()
    assert rows[0]["id"] == event["id"]
    assert rows[0]["status"] == "dismissed"


def test_accept_adds_an_exact_allowlist_entry(tmp_path):
    store = SentinelStore(tmp_path)
    _dismiss(store)
    entry = learning.accept(store, KEY, now=NOW)
    assert entry["kind"] == "finding"
    assert entry["value"] == KEY
    assert store.is_allowed("finding", KEY)
    assert learning.suggestions(store, now=NOW) == []


def test_removing_the_exception_restores_the_suggestion(tmp_path):
    store = SentinelStore(tmp_path)
    _dismiss(store)
    learning.accept(store, KEY, now=NOW)
    assert store.remove_allowlist("finding", KEY)
    assert not store.is_allowed("finding", KEY)
    assert [row["dedupe_key"] for row in learning.suggestions(store, now=NOW)] == [KEY]


def test_accept_requires_a_proposed_pattern(tmp_path):
    store = SentinelStore(tmp_path)
    with pytest.raises(ValueError):
        learning.accept(store, "process.other:subject", now=NOW)
    _dismiss(store, count=2)
    with pytest.raises(ValueError):
        learning.accept(store, KEY, now=NOW)


def test_ignore_snoozes_then_waits_for_a_new_dismissal(tmp_path):
    store = SentinelStore(tmp_path)
    event, _pattern = _dismiss(store)
    ignored = learning.ignore(store, KEY, now=NOW + timedelta(minutes=3))
    assert ignored["ignored_until"].startswith("2026-12-19")

    assert learning.suggestions(store, now=NOW + timedelta(days=1)) == []
    assert learning.suggestions(store, now=NOW + timedelta(days=31)) == []

    store.set_finding_status(event, "dismissed",
                             now=NOW + timedelta(days=33))
    rows = learning.suggestions(store, now=NOW + timedelta(days=33))
    assert [row["dedupe_key"] for row in rows] == [KEY]


def test_ignore_requires_a_proposed_pattern(tmp_path):
    store = SentinelStore(tmp_path)
    with pytest.raises(ValueError):
        learning.ignore(store, KEY, now=NOW)


def test_corrupt_learning_file_fails_loudly(tmp_path):
    store = SentinelStore(tmp_path)
    event = store.append_event(_finding())
    store.data_dir.mkdir(parents=True, exist_ok=True)
    (store.data_dir / "learning.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(RuntimeError):
        store.set_finding_status(event, "dismissed", now=NOW)


def test_learning_state_is_persisted_across_instances(tmp_path):
    store = SentinelStore(tmp_path)
    _dismiss(store)
    restarted = SentinelStore(tmp_path)
    assert [row["dedupe_key"] for row in learning.suggestions(restarted, now=NOW)] == [KEY]


def test_accepted_pattern_is_not_recorded_by_the_engine(tmp_path):
    store = SentinelStore(tmp_path)
    exe = TEMP + r"\invoice.exe"
    process = FakeProcessMonitor([_proc(10, exe)])
    engine = _engine(store, process, clock=lambda: NOW)
    engine.scan_once(now=NOW)

    process.rows.append(_proc(500, exe))
    first = engine.scan_once(now=NOW + timedelta(minutes=16))
    assert [finding["rule_id"] for finding in first["findings"]] == [
        "process.temp_executable"]
    assert len(store.events()) == 1

    event = store.events()[0]
    for index in range(3):
        store.set_finding_status(event, "dismissed",
                                 now=NOW + timedelta(minutes=17 + index))
    learning.accept(store, KEY, now=NOW + timedelta(minutes=20))

    process.rows.append(_proc(501, exe))
    second = engine.scan_once(now=NOW + timedelta(hours=1))
    assert second["findings"] == []
    assert second["learned_suppressed"] == 1
    assert len(store.events()) == 1
