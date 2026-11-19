"""Deterministic Sentinel chat answers: listed findings, notifications, scans.

These questions used to burn 10-15 s of model time to restate stored state;
they are answered from the store with zero model tokens and no tool calls.
Explanatory questions ("why", "what should I do") still go to the agent.
"""
from types import SimpleNamespace

from brain.sentinel import tools


class FakeStore:
    def __init__(self, events=(), notifications=()):
        self._events = list(events)
        self._notifications = list(notifications)

    def events(self, limit=50, min_severity=None):
        return self._events[:limit]

    def notifications(self, limit=50, unread_only=False):
        rows = [row for row in self._notifications
                if not unread_only or not row.get("read")]
        return rows[:limit]

    def unread_notification_count(self):
        return sum(1 for row in self._notifications if not row.get("read"))


def _event(**overrides):
    row = {
        "id": "e1", "rule_id": "persistence.new_scheduled_task",
        "category": "persistence", "severity": "LOW", "confidence": 0.4,
        "title": "New scheduled task was created",
        "subject": "\\Microsoft\\Windows\\WOF\\WIM-Hash-Validation",
        "evidence": {"name": "\\WIM-Hash-Validation", "run_as": "SYSTEM"},
        "recommendation": "Confirm the task is expected.",
        "verified": True, "status": "new",
        "created_at": "2026-11-19T05:27:34+00:00",
    }
    row.update(overrides)
    return row


def _engine(events=(), notifications=()):
    ctx = SimpleNamespace(store=FakeStore(events, notifications),
                          scan_running=False, scans=0)
    def scan_once():
        ctx.scans += 1
        return {"status": "ok", "scanned_at": "2026-11-19T06:00:00+00:00",
                "baseline": False, "automation": "stopped", "suppressed": 0,
                "findings": [_event(id="e2", title="New task")],
                "incidents": [], "sources": {"processes": "ok"}}
    ctx.scan_once = scan_once
    return ctx


def test_listing_findings_is_deterministic():
    engine = _engine([_event(), _event(id="e0", severity="INFO",
                                       title="Old note")])
    answer = tools.findings_answer(engine, "Show my open Sentinel findings.")
    assert answer is not None
    assert "LOW" in answer
    assert "New scheduled task was created" in answer
    assert "persistence.new_scheduled_task" in answer


def test_listing_reports_when_nothing_is_recorded():
    answer = tools.findings_answer(_engine(), "List my Sentinel findings.")
    assert answer is not None
    assert "no findings" in answer.casefold()


def test_latest_finding_detail_includes_evidence_and_recommendation():
    engine = _engine([_event(), _event(id="e0", title="Older")])
    answer = tools.findings_answer(engine, "Explain my most recent Sentinel finding.")
    assert answer is not None
    assert "LOW" in answer
    assert "\\WIM-Hash-Validation" in answer
    assert "Confirm the task is expected." in answer
    assert "Older" not in answer


def test_explanatory_sentinel_questions_stay_on_the_agent():
    engine = _engine([_event()])
    assert tools.findings_answer(
        engine, "Why did Sentinel flag this scheduled task?") is None
    assert tools.findings_answer(
        engine, "What should I do about my latest finding?") is None
    assert tools.findings_answer(
        engine, "Which scheduled-task findings has Sentinel recorded?") is None


def test_unread_notifications_are_listed_deterministically():
    notif = [{"id": "n1", "title": "New LOW finding",
              "message": "Scheduled task created", "read": False,
              "created_at": "2026-11-19T05:28:00+00:00"},
             {"id": "n0", "title": "Old", "message": "x", "read": True,
              "created_at": "2026-11-18T05:28:00+00:00"}]
    answer = tools.notifications_answer(_engine(notifications=notif),
                                        "Show my unread Sentinel notifications.")
    assert answer is not None
    assert "New LOW finding" in answer
    assert "Scheduled task created" in answer
    assert "Old" not in answer


def test_notifications_answer_reports_empty_state():
    answer = tools.notifications_answer(_engine(),
                                        "Show my unread Sentinel notifications.")
    assert answer is not None
    assert "no unread" in answer.casefold()


def test_scan_request_runs_one_read_only_scan():
    engine = _engine()
    answer = tools.scan_answer(engine, "Run a security scan now.")
    assert answer is not None
    assert engine.scans == 1
    assert "scan" in answer.casefold()
    assert "1" in answer


def test_scan_request_while_running_does_not_start_another():
    engine = _engine()
    engine.scan_running = True
    answer = tools.scan_answer(engine, "Run a security scan now.")
    assert answer is not None
    assert engine.scans == 0
    assert "already running" in answer.casefold()


def test_non_scan_questions_do_not_trigger_a_scan():
    engine = _engine()
    assert tools.scan_answer(engine, "Show my findings.") is None
    assert engine.scans == 0
