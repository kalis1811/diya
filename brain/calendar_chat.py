"""Small, read-only calendar answers for common caretaker follow-ups."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

_PERIOD_PATTERN = r"today|tomorrow|this week"
_DIRECT_CALENDAR_QUESTION = re.compile(
    rf"^\s*(?:what do i have|what(?:'s| is) on my calendar|"
    rf"what meetings? do i have|what events? do i have|"
    rf"what appointments? do i have)(?:\s+(?:on\s+)?({_PERIOD_PATTERN}))?\s*[?.!]*\s*$",
    re.IGNORECASE,
)
_CALENDAR_SUBJECT = re.compile(r"\b(?:calendar|meetings?|events?|appointments?)\b", re.I)
_DATE_FOLLOW_UP = re.compile(r"^\s*(?:and\s+)?what about\s+(today|tomorrow|this week)\s*[?.!]*\s*$", re.I)


def calendar_period(question: str, history: list[dict[str, Any]] | None = None) -> str | None:
    """Return a period only for clear calendar questions or calendar follow-ups."""
    direct = _DIRECT_CALENDAR_QUESTION.fullmatch(question)
    if direct:
        return (direct.group(1) or "this week").casefold()
    date_follow_up = _DATE_FOLLOW_UP.fullmatch(question)
    if not date_follow_up:
        return None
    for item in reversed(history or []):
        if item.get("role") == "user" and _CALENDAR_SUBJECT.search(item.get("content", "")):
            return date_follow_up.group(1).casefold()
    return None


def _event_date(value: str) -> date | None:
    if not value:
        return None
    try:
        if "T" not in value:
            return date.fromisoformat(value)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone()
        return parsed.date()
    except ValueError:
        return None


def _event_time(value: str) -> str:
    if "T" not in value:
        return "All day"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone()
        return parsed.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    except ValueError:
        return "Time not available"


def summarize_calendar(events: list[dict[str, Any]], period: str, *,
                       today: date | None = None) -> str:
    """Return a concise summary of matching events without exposing descriptions."""
    today = today or datetime.now().astimezone().date()
    if period == "today":
        start, end, label = today, today + timedelta(days=1), "today"
    elif period == "tomorrow":
        start, end, label = today + timedelta(days=1), today + timedelta(days=2), "tomorrow"
    else:
        start, end, label = today, today + timedelta(days=7), "this week"

    matches = []
    for event in events:
        raw_start = str(event.get("start") or "")
        event_day = _event_date(raw_start)
        if event_day is None or not (start <= event_day < end):
            continue
        title = " ".join(str(event.get("title") or "(untitled event)").split())[:160]
        location = " ".join(str(event.get("location") or "").split())[:120]
        detail = f"{_event_time(raw_start)} — {title}"
        if location:
            detail += f" at {location}"
        matches.append(detail)

    if not matches:
        return f"Your calendar is clear {label}."
    shown = matches[:5]
    summary = f"You have {len(matches)} calendar event{'s' if len(matches) != 1 else ''} {label}: "
    summary += "; ".join(shown) + "."
    if len(matches) > len(shown):
        summary += f" And {len(matches) - len(shown)} more."
    return summary

