"""Per-conversation behavioral state, persisted with the conversation.

The state manager owns mode transitions; prompt construction only reads the
resolved boolean. History-only callers (no conversation id) get a derived
value for that turn and nothing is persisted.
"""
from __future__ import annotations

import re

REASON_PROFANITY = "profanity"
REASON_APOLOGY = "apology"
REASON_MANUAL = "manual"
REASON_BACKFILL = "backfill"

# Deliberately explicit and word-bounded: this must not fire on "class" or
# "assassin". Keep slurs out of the trigger list; they may still be refused by
# the model, but they are not a playful-mode invitation.
_PROFANITY_RE = re.compile(
    r"\b(?:fuck|fucked|fucker|fucking|fuk|fck|shit|shitty|bullshit|"
    r"bitch|bastard|asshole|dickhead|dick|cunt|piss|pissed|crap|wtf|stfu|"
    r"cock|cockhead|prick|pussy|twat|wanker|slut|whore|skank)\b|"
    r"\b(?:thevdiya|thevidiya|thayoli|otha|oththa|punda|pundai|oombu|oombi|"
    r"koothi|soothu|myiru|mayiru|naaye|panni|loosu|poda|podi)\b",
    re.IGNORECASE,
)

_APOLOGY_RE = re.compile(
    r"\b(?:sorry|my\s+bad|apolog(?:y|ies|ize|ise|ized|ised)|forgive\s+me|"
    r"i\s+was\s+wrong|i\s+didn'?t\s+mean\s+(?:that|it)|"
    r"mannippu|mannichi|mannichidu|manichidu|mannikavum|"
    r"thappu\s+en\s+thappu)\b",
    re.IGNORECASE,
)


def has_profanity(text: str) -> bool:
    return bool(_PROFANITY_RE.search(text or ""))


def is_apology(text: str) -> bool:
    return bool(_APOLOGY_RE.search(text or ""))


def derive_savage(history: list[dict] | None) -> bool:
    """Derive mode from the newest user event in a bounded history window."""
    for item in reversed(history or []):
        if not isinstance(item, dict) or item.get("role") != "user":
            continue
        content = str(item.get("content") or "")
        if is_apology(content):
            return False
        if has_profanity(content):
            return True
    return False


def _transition(current: bool, question: str) -> bool:
    if is_apology(question):
        return False
    if has_profanity(question):
        return True
    return current


def _reason(question: str) -> str:
    if is_apology(question):
        return REASON_APOLOGY
    if has_profanity(question):
        return REASON_PROFANITY
    return REASON_BACKFILL


class ConversationStateManager:
    def __init__(self, storage):
        self._storage = storage

    @property
    def _persistent(self) -> bool:
        return bool(self._storage and self._storage.mongo_ready)

    def resolve(self, conversation_id: str | None, question: str,
                history: list[dict] | None, override: bool | None = None) -> bool:
        """Resolve the mode for one turn and persist any transition."""
        if override is not None:
            if conversation_id and self._persistent:
                self._storage.set_conversation_mode(
                    conversation_id, override, REASON_MANUAL)
            return override
        if conversation_id and self._persistent:
            current = self._storage.get_conversation_mode(conversation_id)
            if current is None:
                current = derive_savage(history)
                next_state = _transition(current, question)
                self._storage.set_conversation_mode(
                    conversation_id, next_state, _reason(question))
                return next_state
            next_state = _transition(current, question)
            if next_state != current:
                self._storage.set_conversation_mode(
                    conversation_id, next_state, _reason(question))
            return next_state
        return _transition(derive_savage(history), question)

    def get(self, conversation_id: str | None,
            history: list[dict] | None = None) -> bool:
        """Read mode for a conversation, backfilling legacy conversations."""
        if not conversation_id or not self._persistent:
            return derive_savage(history)
        current = self._storage.get_conversation_mode(conversation_id)
        if current is not None:
            return current
        derived = derive_savage(history)
        self._storage.set_conversation_mode(
            conversation_id, derived, REASON_BACKFILL)
        return derived

    def set(self, conversation_id: str | None, savage: bool) -> bool:
        """Set mode explicitly; without persistence the caller keeps it locally."""
        if conversation_id and self._persistent:
            self._storage.set_conversation_mode(
                conversation_id, savage, REASON_MANUAL)
        return bool(savage)

    def resolve_hacking(self, conversation_id: str | None,
                        override: bool | None = None) -> bool:
        """Resolve the manual Hacking mode; it never auto-triggers from text."""
        if override is not None:
            if conversation_id and self._persistent:
                self._storage.set_conversation_hacking(
                    conversation_id, override, REASON_MANUAL)
            return bool(override)
        if conversation_id and self._persistent:
            return bool(self._storage.get_conversation_hacking(conversation_id))
        return False

    def get_hacking(self, conversation_id: str | None) -> bool:
        if not conversation_id or not self._persistent:
            return False
        return bool(self._storage.get_conversation_hacking(conversation_id))

    def set_hacking(self, conversation_id: str | None, hacking: bool) -> bool:
        if conversation_id and self._persistent:
            self._storage.set_conversation_hacking(
                conversation_id, hacking, REASON_MANUAL)
        return bool(hacking)
