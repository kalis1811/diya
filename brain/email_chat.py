"""Intent parsing and output validation for explicit chat-based email drafts."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

_DRAFT_REQUEST = re.compile(
    r"\b(?:draft|write|compose|prepare)\b.{0,60}\b(?:e-?mail|mail)\b|"
    r"\b(?:e-?mail|mail)\b.{0,60}\b(?:draft|write|compose|prepare)\b",
    re.IGNORECASE | re.DOTALL,
)
_NEGATED_DRAFT = re.compile(
    r"\b(?:don't|do not|never|not)\s+(?:want\s+to\s+)?"
    r"(?:draft|write|compose|prepare)\b|\bno need to\s+"
    r"(?:draft|write|compose|prepare)\b", re.I)
_EMAIL_ADDRESS = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?![\w.-])")
_DRAFT_RECIPIENT_QUESTION = "Who should I address this email draft to? Please give me their email address."
_SEND_REQUEST = re.compile(
    r"^\s*(?:(?:please\s+)?(?:can|could|would|will)\s+you\s+)?"
    r"(?:please\s+)?(?:send|forward)\b.{0,80}\b(?:e-?mail|mail)\b",
    re.IGNORECASE | re.DOTALL,
)
_SEND_EXISTING_DRAFT = re.compile(
    r"^\s*(?:(?:please\s+)?(?:can|could|would|will)\s+you\s+)?"
    r"(?:please\s+)?(?:send|forward)\s+(?:it|that|this|the draft|the email)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EmailDraftIntent:
    request: str
    recipient: str | None


def is_email_send_request(question: str, history: list[dict] | None = None) -> bool:
    if _SEND_REQUEST.search(question):
        return True
    if not _SEND_EXISTING_DRAFT.search(question):
        return False
    return any(
        item.get("role") == "assistant"
        and item.get("content", "").startswith("I saved a Gmail draft for ")
        for item in (history or [])[-2:])


def prior_saved_draft_reply(question: str, history: list[dict] | None) -> str | None:
    """Reuse the immediately previous successful result on an identical retry."""
    messages = history or []
    if len(messages) < 2:
        return None
    user, assistant = messages[-2:]
    answer = assistant.get("content", "")
    if (user.get("role") == "user" and user.get("content", "").strip() == question.strip()
            and assistant.get("role") == "assistant"
            and answer.startswith("I saved a Gmail draft for ")
            and answer.endswith("It hasn't been sent.")):
        return answer
    return None


def parse_email_draft_intent(question: str, history: list[dict] | None = None
                             ) -> EmailDraftIntent | None:
    """Recognize explicit draft requests and a direct answer to the recipient prompt."""
    match = _DRAFT_REQUEST.search(question)
    if match and not _NEGATED_DRAFT.search(question):
        return EmailDraftIntent(question.strip(), _EMAIL_ADDRESS.search(question).group(0)
                                if _EMAIL_ADDRESS.search(question) else None)

    messages = history or []
    for index in range(len(messages) - 1, 0, -1):
        assistant = messages[index]
        user = messages[index - 1]
        if (assistant.get("role") == "assistant"
                and _DRAFT_RECIPIENT_QUESTION.casefold() in
                assistant.get("content", "").casefold()
                and user.get("role") == "user"
                and _DRAFT_REQUEST.search(user.get("content", ""))
                and not _NEGATED_DRAFT.search(user.get("content", ""))):
            recipient = _EMAIL_ADDRESS.search(question)
            if recipient:
                return EmailDraftIntent(user["content"].strip(), recipient.group(0))
            return EmailDraftIntent(user["content"].strip(), None)
    return None


def parse_generated_draft(raw: str) -> tuple[str, str]:
    """Parse and bound model-produced subject/body without accepting extra fields."""
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I).strip()
    try:
        payload = json.loads(text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("The local model did not return a valid email draft.") from exc
    if (not isinstance(payload, dict) or set(payload) != {"subject", "body"}
            or not isinstance(payload["subject"], str)
            or not isinstance(payload["body"], str)):
        raise ValueError("The local model returned an incomplete email draft.")
    subject, body = payload["subject"].strip(), payload["body"].strip()
    if (not subject or len(subject) > 500 or "\n" in subject or "\r" in subject
            or not body or len(body) > 20000):
        raise ValueError("The local model returned an invalid email subject or body.")
    return subject, body


RECIPIENT_CLARIFICATION = _DRAFT_RECIPIENT_QUESTION
