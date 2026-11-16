from types import SimpleNamespace

import pytest

from brain.api import QueryRequest, create_app
from brain.config import Settings
from brain.email_chat import (
    RECIPIENT_CLARIFICATION,
    is_email_send_request,
    parse_email_draft_intent,
    parse_generated_draft,
    prior_saved_draft_reply,
)
from brain.integrations import GmailIntegration, GmailIntegrationError
from brain.ollama_client import OllamaClient, OllamaDown


def _query_route(tmp_path):
    settings = Settings(raw_dir=tmp_path / "raw", tts_engine="off", stt_engine="off")
    app = create_app(settings=settings, engine=object(), tts=object(), stt=object())
    return next(route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/query")


def test_email_intent_requires_explicit_draft_request_and_captures_recipient():
    intent = parse_email_draft_intent(
        "Write an email to Mira@example.com explaining the delay.")
    assert intent.request == "Write an email to Mira@example.com explaining the delay."
    assert intent.recipient == "Mira@example.com"
    assert parse_email_draft_intent("Tell me about an email from Mira.") is None
    assert parse_email_draft_intent("Don't write an email to Mira.") is None
    assert parse_email_draft_intent("I don't want to draft an email to Mira.") is None


def test_email_send_request_is_never_misrouted_to_draft_creation():
    assert is_email_send_request("Please send an email to Mira about the delay.")
    assert not is_email_send_request("When did I send that email?")
    assert is_email_send_request("Send it", [{
        "role": "assistant", "content": "I saved a Gmail draft for Mira with subject “Delay.” It hasn't been sent.",
    }])
    assert not is_email_send_request("Send it", [])


def test_email_recipient_clarification_can_be_completed_in_follow_up():
    history = [
        {"role": "user", "content": "Write an email explaining the delay."},
        {"role": "assistant", "content": RECIPIENT_CLARIFICATION},
    ]
    intent = parse_email_draft_intent("Mira@example.com", history)
    assert intent.request == "Write an email explaining the delay."
    assert intent.recipient == "Mira@example.com"


def test_identical_draft_retry_reuses_prior_successful_reply():
    question = "Write an email to Mira@example.com explaining the delay."
    answer = "I saved a Gmail draft for Mira@example.com with subject “Delay.” It hasn't been sent."
    history = [{"role": "user", "content": question},
               {"role": "assistant", "content": answer}]
    assert prior_saved_draft_reply(question, history) == answer
    assert prior_saved_draft_reply("Write another draft", history) is None


def test_generated_email_json_is_validated_and_bounded():
    assert parse_generated_draft(
        '```json\n{"subject":"Delay update","body":"We are delayed."}\n```') == (
            "Delay update", "We are delayed.")
    with pytest.raises(ValueError, match="valid email draft"):
        parse_generated_draft("I saved the draft!")
    with pytest.raises(ValueError, match="invalid email subject"):
        parse_generated_draft('{"subject":"bad\\nsubject","body":"text"}')
    with pytest.raises(ValueError, match="incomplete email draft"):
        parse_generated_draft('{"subject":"Hi","body":"text","send":true}')


def test_chat_draft_asks_for_missing_recipient_before_calling_services(tmp_path, monkeypatch):
    monkeypatch.setattr(GmailIntegration, "status", lambda _self: pytest.fail("unexpected Gmail call"))
    monkeypatch.setattr(OllamaClient, "chat", lambda *_args, **_kwargs: pytest.fail("unexpected LLM call"))
    result = _query_route(tmp_path)(QueryRequest(question="Write an email explaining the delay."))
    assert result["answer"] == RECIPIENT_CLARIFICATION


def test_chat_draft_requires_gmail_connection_before_model_generation(tmp_path, monkeypatch):
    monkeypatch.setattr(GmailIntegration, "status", lambda _self: {"connected": False})
    monkeypatch.setattr(OllamaClient, "chat", lambda *_args, **_kwargs: pytest.fail("unexpected LLM call"))
    result = _query_route(tmp_path)(QueryRequest(
        question="Write an email to Mira@example.com explaining the delay."))
    assert "Gmail isn't connected" in result["answer"]


def test_chat_draft_saves_only_after_model_and_gmail_success(tmp_path, monkeypatch):
    saved = []
    monkeypatch.setattr(GmailIntegration, "status", lambda _self: {"connected": True})

    def generate(_self, messages, **_kwargs):
        assert "Return only a JSON object" in messages[0]["content"]
        assert "Mira@example.com" in messages[1]["content"]
        assert "severe weather" in messages[1]["content"]
        return SimpleNamespace(text='{"subject":"Delay update","body":"I wanted to share a delay."}')

    def create_draft(_self, to, subject, body):
        saved.append((to, subject, body))
        return {"id": "draft-1", "message": "Draft saved in Gmail. Diya did not send it."}

    monkeypatch.setattr(OllamaClient, "chat", generate)
    monkeypatch.setattr(GmailIntegration, "create_draft", create_draft)
    result = _query_route(tmp_path)(QueryRequest(
        question="Write an email to Mira@example.com explaining the delay.",
        history=[{"role": "user", "content": "The shipment was delayed by severe weather."}],
    ))

    assert saved == [("Mira@example.com", "Delay update", "I wanted to share a delay.")]
    assert result["answer"] == (
        "I saved a Gmail draft for Mira@example.com with subject “Delay update.” It hasn't been sent.")


def test_chat_draft_reports_local_model_failure_without_saving(tmp_path, monkeypatch):
    saved = []
    monkeypatch.setattr(GmailIntegration, "status", lambda _self: {"connected": True})
    monkeypatch.setattr(OllamaClient, "chat", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        OllamaDown("local model is unavailable")))
    monkeypatch.setattr(GmailIntegration, "create_draft", lambda *_args, **_kwargs: saved.append(True))
    result = _query_route(tmp_path)(QueryRequest(
        question="Draft an email to Mira@example.com about the delay."))
    assert "couldn't prepare" in result["answer"]
    assert not saved


def test_chat_send_request_explains_unsent_boundary(tmp_path, monkeypatch):
    monkeypatch.setattr(GmailIntegration, "create_draft", lambda *_args, **_kwargs: pytest.fail("must not draft"))
    result = _query_route(tmp_path)(QueryRequest(
        question="Please send an email to Mira@example.com about the delay."))
    assert result["answer"] == (
        "I can't send email from Diya. I can prepare an unsent Gmail draft "
        "for you to review if you ask me to draft one.")


def test_chat_follow_up_send_never_sends_existing_draft(tmp_path, monkeypatch):
    monkeypatch.setattr(GmailIntegration, "create_draft", lambda *_args, **_kwargs: pytest.fail("must not draft"))
    result = _query_route(tmp_path)(QueryRequest(
        question="Send it",
        history=[{"role": "assistant", "content": (
            "I saved a Gmail draft for Mira with subject “Delay.” It hasn't been sent.")}],
    ))
    assert "I can't send email" in result["answer"]


def test_chat_draft_identical_retry_does_not_create_second_gmail_draft(tmp_path, monkeypatch):
    question = "Write an email to Mira@example.com explaining the delay."
    answer = "I saved a Gmail draft for Mira@example.com with subject “Delay.” It hasn't been sent."
    monkeypatch.setattr(GmailIntegration, "status", lambda *_args: pytest.fail("unexpected Gmail check"))
    monkeypatch.setattr(OllamaClient, "chat", lambda *_args, **_kwargs: pytest.fail("unexpected LLM call"))
    monkeypatch.setattr(GmailIntegration, "create_draft", lambda *_args, **_kwargs: pytest.fail("duplicate draft"))
    result = _query_route(tmp_path)(QueryRequest(
        question=question,
        history=[{"role": "user", "content": question},
                 {"role": "assistant", "content": answer}],
    ))
    assert result["answer"] == answer
