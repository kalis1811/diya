"""Small, deterministic parser for conversational one-time reminders."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta


_INTENT = re.compile(
    r"\b(?:remind\s+me|set\s+(?:a\s+)?reminder|create\s+(?:a\s+)?reminder)\b",
    re.I,
)
_REMEMBER_THIS = re.compile(r"\b(?:remember\s+this|don't\s+let\s+me\s+forget)\b", re.I)
_CLOCK = re.compile(r"\b(?:at\s+)?(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ampm>a\.?m\.?|p\.?m\.?)\b", re.I)
_RELATIVE = re.compile(r"\bin\s+(?P<n>\d+)\s*(?P<u>minutes?|mins?|hours?|hrs?|days?)\b", re.I)
_DATE = re.compile(r"\b(?P<day>today|tonight|this\s+evening|tomorrow)\b", re.I)
_AT = re.compile(r"\bat\s+\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)\b", re.I)
_TIME_ONLY = re.compile(
    r"^\s*(?:at\s+)?\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)\s*[.!]?\s*$",
    re.I,
)


@dataclass(frozen=True)
class ReminderIntent:
    objective: str | None
    remind_at: datetime | None
    clarification: str | None = None


def parse_reminder(question: str, now: datetime | None = None) -> ReminderIntent | None:
    """Parse an explicit reminder request without guessing missing times."""
    explicit_intent = _INTENT.search(question)
    date = _DATE.search(question)
    remember_intent = _REMEMBER_THIS.search(question)
    if not explicit_intent and not (remember_intent and date):
        return None
    now = (now or datetime.now().astimezone()).astimezone()
    clean = question.strip().rstrip("?.! ")
    relative = _RELATIVE.search(clean)
    clock = _CLOCK.search(clean)
    date_matches = list(_DATE.finditer(clean))
    date = next((match for match in date_matches
                 if match.group("day").casefold() in {"tonight", "this evening"}), None)
    date = date or next((match for match in date_matches
                         if match.group("day").casefold() == "tomorrow"), None)
    date = date or next(iter(date_matches), None)
    if relative:
        n = int(relative.group("n"))
        unit = relative.group("u").casefold()
        delta = timedelta(days=n) if unit.startswith("day") else timedelta(hours=n) if unit.startswith(("hour", "hr")) else timedelta(minutes=n)
        when = now + delta
    elif clock:
        hour, minute = int(clock.group("h")), int(clock.group("m") or 0)
        if not 1 <= hour <= 12 or minute >= 60:
            return ReminderIntent(None, None, "Please give a valid reminder time, such as 8:30 PM.")
        period = clock.group("ampm").casefold()[0]
        hour = hour % 12 + (12 if period == "p" else 0)
        day_name = date.group("day").casefold().replace(" ", " ") if date else ""
        day = now.date() + (timedelta(days=1) if day_name == "tomorrow" else timedelta())
        when = datetime(day.year, day.month, day.day, hour, minute, tzinfo=now.tzinfo)
        if when <= now:
            if date:
                return ReminderIntent(None, None, "That time has passed. What future date should I use?")
            return ReminderIntent(None, None, "That time has passed today. Should I set it for tomorrow or another date?")
    else:
        if date and date.group("day").casefold() in {"tonight", "this evening"}:
            return ReminderIntent(None, None, "What time tonight should I remind you? For example, 8 PM.")
        if date and date.group("day").casefold() == "today":
            return ReminderIntent(None, None, "What time today should I remind you? For example, 8 PM.")
        if date and date.group("day").casefold() == "tomorrow":
            return ReminderIntent(None, None, "What time tomorrow should I remind you? For example, 9 AM.")
        return ReminderIntent(None, None, "What date and time should I remind you? For example, ‘tomorrow at 9 AM’ or ‘in 30 minutes’.")

    objective = clean
    objective = _INTENT.sub("", objective, count=1).strip(" ,:;-")
    objective = _REMEMBER_THIS.sub("", objective, count=1).strip(" ,:;-")
    objective = _RELATIVE.sub("", objective, count=1).strip(" ,:;-")
    objective = _AT.sub("", objective, count=1).strip(" ,:;-")
    objective = _DATE.sub("", objective, count=1).strip(" ,:;-")
    objective = re.sub(r"\b(?:tonight|this\s+evening)\b", "", objective, flags=re.I).strip(" ,:;-")
    objective = re.sub(r"^(?:to|about)\s+", "", objective, flags=re.I).strip()
    objective = re.sub(r"^for\s+", "", objective, flags=re.I).strip()
    objective = re.sub(r"^(?:i\s+need\s+to|i\s+have\s+to|i\s+should|i\s+must)\s+", "", objective, flags=re.I).strip()
    if not objective:
        return ReminderIntent(None, None, "What should I remind you to do?")
    return ReminderIntent(objective, when)
