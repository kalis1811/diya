from datetime import date, timedelta

import pytest

from brain.api import QueryRequest, create_app
from brain.calendar_chat import calendar_period, summarize_calendar
from brain.config import Settings
from brain.integrations import GmailIntegration, GmailIntegrationError


@pytest.mark.parametrize(("question", "expected"), [
    ("What do I have tomorrow?", "tomorrow"),
    ("What's on my calendar today?", "today"),
    ("What meetings do I have this week?", "this week"),
    ("What can I do tomorrow?", None),
])
def test_calendar_intent_requires_clear_calendar_language(question, expected):
    assert calendar_period(question) == expected


def test_calendar_follow_up_uses_prior_calendar_topic():
    history = [{"role": "user", "content": "What's on my calendar today?"}]
    assert calendar_period("What about tomorrow?", history) == "tomorrow"
    assert calendar_period("What about tomorrow?", []) is None


def test_calendar_summary_is_concise_and_filters_to_requested_local_date():
    today = date(2026, 10, 28)
    events = [
        {"title": "Dentist", "start": "2026-10-29T15:00:00+05:30",
         "location": "Clinic", "description": "Do not read this aloud."},
        {"title": "Earlier", "start": "2026-10-28T10:00:00+05:30"},
        {"title": "All day", "start": "2026-10-29"},
    ]
    answer = summarize_calendar(events, "tomorrow", today=today)
    assert answer == "You have 2 calendar events tomorrow: 3 PM — Dentist at Clinic; All day — All day."
    assert "Do not read this aloud" not in answer


def _query_route(tmp_path):
    settings = Settings(raw_dir=tmp_path / "raw", tts_engine="off", stt_engine="off")
    app = create_app(settings=settings, engine=object(), tts=object(), stt=object())
    return next(route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/query")


def test_chat_calendar_question_calls_read_only_calendar_service(tmp_path, monkeypatch):
    calls = []

    def calendar_events(self, *, days, limit):
        calls.append((days, limit))
        return [{"title": "Team check-in", "start": (
            date.today() + timedelta(days=1)).isoformat()}]

    monkeypatch.setattr(GmailIntegration, "calendar_events", calendar_events)
    query = _query_route(tmp_path)
    result = query(QueryRequest(question="What do I have tomorrow?"))

    assert calls == [(2, 100)]
    assert result["answer"].startswith("You have 1 calendar event tomorrow")
    assert result["sources"] == []


def test_chat_calendar_failure_is_reported_without_inventing_events(tmp_path, monkeypatch):
    def unavailable(self, *, days, limit):
        raise GmailIntegrationError("Reconnect Google to grant read-only Calendar access.")

    monkeypatch.setattr(GmailIntegration, "calendar_events", unavailable)
    result = _query_route(tmp_path)(QueryRequest(question="What do I have tomorrow?"))
    assert result["answer"] == (
        "I couldn't check your calendar. Reconnect Google to grant read-only Calendar access.")
