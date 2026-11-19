"""Owner-approved active learning over dismissed Sentinel findings.

Dismissals are the only learning signal: three dismissals of the exact
rule+subject propose an exception, and the exception only takes effect when
the owner accepts it. Accepting adds an exact-match ``finding`` allowlist
entry; there are no wildcards and nothing is applied automatically.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from brain.sentinel.store import SentinelStore

SUGGESTION_THRESHOLD = 3
SNOOZE_DAYS = 30
DISMISSAL_STATUSES = ("dismissed", "false_positive")


def _moment(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def _parse(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _eligible(pattern: dict, *, allowed: bool, now: datetime) -> bool:
    if allowed:
        return False
    dismissals = [_parse(value) for value in pattern.get("dismissals") or []]
    dismissals = [value for value in dismissals if value is not None]
    if len(dismissals) < SUGGESTION_THRESHOLD:
        return False
    ignored_until = _parse(pattern.get("ignored_until") or "")
    if ignored_until is not None:
        if now < ignored_until:
            return False
        cutoff = _parse(pattern.get("ignored_at") or "") or ignored_until
        if not any(value > cutoff for value in dismissals):
            return False
    return True


def suggestions(store: SentinelStore, now: datetime | None = None) -> list[dict]:
    moment = _moment(now)
    rows = []
    for pattern in store.learning_patterns():
        key = str(pattern.get("dedupe_key") or "").casefold()
        if not key or not _eligible(
                pattern, allowed=store.is_allowed("finding", key), now=moment):
            continue
        dismissals = list(pattern.get("dismissals") or [])
        rows.append({
            "dedupe_key": key,
            "rule_id": pattern.get("rule_id", ""),
            "subject": pattern.get("subject", ""),
            "status": pattern.get("status", "new"),
            "dismissal_count": len(dismissals),
            "last_dismissed_at": dismissals[-1] if dismissals else "",
        })
    rows.sort(key=lambda row: (row["dismissal_count"],
                               row["last_dismissed_at"]), reverse=True)
    return rows


def _require_suggestion(store: SentinelStore, dedupe_key: str,
                        now: datetime) -> tuple[str, dict]:
    key = str(dedupe_key).strip().casefold()
    if not key:
        raise ValueError("dedupe_key must not be blank")
    match = next((row for row in suggestions(store, now=now)
                  if row["dedupe_key"] == key), None)
    if match is None:
        raise ValueError("No proposed learning suggestion matches that dedupe_key")
    return key, match


def accept(store: SentinelStore, dedupe_key: str,
           now: datetime | None = None) -> dict:
    key, match = _require_suggestion(store, dedupe_key, _moment(now))
    return store.add_allowlist(
        "finding", key,
        reason=f"Learned: {match['rule_id']} dismissed "
               f"{match['dismissal_count']} times")


def ignore(store: SentinelStore, dedupe_key: str,
           now: datetime | None = None) -> dict:
    moment = _moment(now)
    key, _match = _require_suggestion(store, dedupe_key, moment)
    return store.set_learning_ignored(
        key, moment + timedelta(days=SNOOZE_DAYS), now=moment)
