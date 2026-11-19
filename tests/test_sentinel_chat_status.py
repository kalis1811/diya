import json
import time

import pytest

from brain.api import _is_sentinel_status_question
from brain.sentinel.engine import SentinelEngine
from brain.sentinel.models import Finding, Severity
from brain.sentinel.store import SentinelStore

from test_api import FakeEngine, make_client


def _finding(rule_id, severity, title):
    return Finding(
        rule_id=rule_id, category="persistence", severity=severity,
        confidence=0.7, title=title, subject=r"\Microsoft\Windows\Foo",
        evidence={"task": "Foo"}, recommendation="Review the scheduled task.")


def _client(tmp_path):
    store = SentinelStore(tmp_path / "sentinel")
    engine = SentinelEngine(store)
    engine.set_enabled(True)
    store.append_event(_finding("persistence.new_scheduled_task", Severity.LOW,
                                "New scheduled task"))
    store.append_event(_finding("persistence.new_scheduled_task_2", Severity.LOW,
                                "New scheduled task (second)"))
    store.append_event(_finding("network.public_connection", Severity.HIGH,
                                "Public remote connection"))
    engine.last_scan = {"scanned_at": "2026-11-19T11:06:00+00:00",
                        "baseline": 414, "suppressed": 0, "sources": {}}
    return make_client(engine=FakeEngine(), sentinel=engine)


@pytest.mark.parametrize("question", [
    "Do I have any Sentinel security findings?",
    "What is the Sentinel status?",
    "Is Sentinel enabled?",
    "Am I safe on this machine?",
    "Is my machine secure?",
    "Is my computer safe?",
])
def test_sentinel_status_answers_instantly_without_model(tmp_path, question):
    client = _client(tmp_path)
    started = time.perf_counter()
    response = client.post("/query", json={"question": question})
    elapsed = time.perf_counter() - started
    assert response.status_code == 200
    body = response.json()
    assert body["timing"]["tokens"] == 0
    assert "agent" not in body
    assert elapsed < 2.0
    assert "Recorded findings: 3" in body["answer"]
    assert "HIGH 1" in body["answer"] and "LOW 2" in body["answer"]
    assert "2026-11-19 11:06" in body["answer"]
    assert "detection evidence" in body["answer"]


def test_sentinel_status_stream_uses_the_deterministic_answer(tmp_path):
    client = _client(tmp_path)
    response = client.post(
        "/query/stream",
        json={"question": "Do I have any Sentinel security findings?"})
    assert response.status_code == 200
    events = [json.loads(line[len("data: "):])
              for line in response.text.splitlines() if line.startswith("data: ")]
    deltas = "".join(event.get("text", "") for event in events
                     if event.get("type") == "delta")
    assert "Recorded findings: 3" in deltas
    final = next(event for event in events if event.get("type") == "final")
    assert final["timing"]["tokens"] == 0
    assert "agent" not in final


@pytest.mark.parametrize("question", [
    "Explain my most recent Sentinel finding.",
    "List my Sentinel findings.",
    "Show my unread Sentinel notifications.",
    "Run a security scan.",
])
def test_sentinel_detail_questions_skip_the_status_summary(question):
    assert not _is_sentinel_status_question(question)


def _stored_client(tmp_path):
    store = SentinelStore(tmp_path / "sentinel")
    engine = SentinelEngine(store)
    engine.set_enabled(True)
    store.append_event(_finding("persistence.new_scheduled_task", Severity.LOW,
                                "New scheduled task"))
    store.add_notification(Severity.LOW, "New LOW finding",
                           "Scheduled task was created")
    engine.last_scan = {"scanned_at": "2026-11-19T11:06:00+00:00",
                        "baseline": 414, "suppressed": 0, "sources": {}}
    return make_client(engine=FakeEngine(), sentinel=engine), engine


@pytest.mark.parametrize("question, expected", [
    ("List my Sentinel findings.", "New scheduled task"),
    ("Explain my most recent Sentinel finding.", "Most recent Sentinel finding"),
    ("Show my unread Sentinel notifications.", "Scheduled task was created"),
])
def test_stored_sentinel_questions_answer_without_the_model(tmp_path, question,
                                                            expected):
    client, _ = _stored_client(tmp_path)
    started = time.perf_counter()
    response = client.post("/query", json={"question": question})
    elapsed = time.perf_counter() - started
    assert response.status_code == 200
    body = response.json()
    assert body["timing"]["tokens"] == 0
    assert "agent" not in body
    assert expected in body["answer"]
    assert elapsed < 2.0


def test_scan_request_runs_one_read_only_scan_without_the_model(tmp_path):
    client, engine = _stored_client(tmp_path)
    calls = []

    def fake_scan_once():
        calls.append(True)
        return {"status": "ok", "scanned_at": "2026-11-19T11:07:00+00:00",
                "baseline": True, "automation": "stopped", "suppressed": 0,
                "findings": [], "incidents": [], "sources": {"processes": "ok"}}

    engine.scan_once = fake_scan_once
    response = client.post("/query", json={"question": "Run a security scan now."})
    assert response.status_code == 200
    body = response.json()
    assert body["timing"]["tokens"] == 0
    assert "read-only Sentinel scan" in body["answer"]
    assert calls == [True]


def test_stored_sentinel_stream_uses_the_deterministic_answer(tmp_path):
    client, _ = _stored_client(tmp_path)
    response = client.post(
        "/query/stream",
        json={"question": "Explain my most recent Sentinel finding."})
    assert response.status_code == 200
    events = [json.loads(line[len("data: "):])
              for line in response.text.splitlines() if line.startswith("data: ")]
    deltas = "".join(event.get("text", "") for event in events
                     if event.get("type") == "delta")
    assert "Most recent Sentinel finding" in deltas
    assert "persistence.new_scheduled_task" in deltas
    final = next(event for event in events if event.get("type") == "final")
    assert final["timing"]["tokens"] == 0
    assert "agent" not in final


@pytest.mark.parametrize("question", [
    "Why does Sentinel flag scheduled tasks?",
    "What should I do about my latest Sentinel finding?",
])
def test_explanatory_sentinel_questions_still_reach_the_agent(tmp_path,
                                                              question,
                                                              monkeypatch):
    from brain.conversational_agent import ConversationalAgent

    monkeypatch.setattr(ConversationalAgent, "run",
                        lambda self, *args, **kwargs: None)
    client, _ = _stored_client(tmp_path)
    response = client.post("/query", json={"question": question})
    assert response.status_code == 200
    assert "agent" in response.json()
