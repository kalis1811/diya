import base64
from email import message_from_bytes
from email.policy import default

import httpx
import pytest

from brain.config import Settings
from brain.integrations import GmailIntegration, GmailIntegrationError


def test_gmail_draft_uses_compose_endpoint_and_never_sends(monkeypatch):
    integration = GmailIntegration(Settings(google_client_id="client-id"))
    integration._access_token = lambda: "access-token"
    calls = []

    class Response:
        status_code = 200
        is_success = True

        def json(self):
            return {"id": "draft-123"}

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return Response()

    monkeypatch.setattr("brain.integrations.httpx.request", request)
    result = integration.create_draft("owner@example.com", "Running late", "I will be late.")

    assert result == {"id": "draft-123", "message": "Draft saved in Gmail. Diya did not send it."}
    assert len(calls) == 1
    method, url, kwargs = calls[0]
    assert (method, url.rsplit("/", 1)[-1]) == ("POST", "drafts")
    assert kwargs["headers"]["Authorization"] == "Bearer access-token"
    raw = kwargs["json"]["message"]["raw"]
    decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    message = message_from_bytes(decoded, policy=default)
    assert message["To"] == "owner@example.com"
    assert message["Subject"] == "Running late"
    assert message.get_content().strip() == "I will be late."


def test_gmail_transport_failure_is_actionable(monkeypatch):
    integration = GmailIntegration(Settings(google_client_id="client-id"))
    integration._access_token = lambda: "access-token"
    monkeypatch.setattr("brain.integrations.httpx.request",
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            httpx.ConnectError("connection refused")))
    with pytest.raises(GmailIntegrationError, match="Google services are unreachable"):
        integration.create_draft("owner@example.com", "Subject", "Body")


def test_gmail_malformed_api_response_is_actionable(monkeypatch):
    integration = GmailIntegration(Settings(google_client_id="client-id"))
    integration._access_token = lambda: "access-token"

    class Response:
        status_code = 200
        is_success = True

        def json(self):
            raise ValueError("invalid JSON")

    monkeypatch.setattr("brain.integrations.httpx.request", lambda *_args, **_kwargs: Response())
    with pytest.raises(GmailIntegrationError, match="invalid Gmail response"):
        integration.create_draft("owner@example.com", "Subject", "Body")


def test_calendar_request_is_read_only_and_normalizes_event(monkeypatch):
    integration = GmailIntegration(Settings(google_client_id="client-id"))
    integration._access_token = lambda: "access-token"
    calls = []

    class Response:
        status_code = 200
        is_success = True

        def json(self):
            return {"items": [{
                "id": "event-1", "summary": "Dentist",
                "start": {"dateTime": "2026-10-29T10:00:00+05:30"},
                "end": {"dateTime": "2026-10-29T10:30:00+05:30"},
                "location": "Clinic", "description": "Bring the form.",
            }]}

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr("brain.integrations.httpx.get", get)
    events = integration.calendar_events(days=2, limit=4)

    assert events == [{
        "id": "event-1", "title": "Dentist",
        "start": "2026-10-29T10:00:00+05:30",
        "end": "2026-10-29T10:30:00+05:30",
        "location": "Clinic", "description": "Bring the form.",
    }]
    url, kwargs = calls[0]
    assert url.endswith("/calendars/primary/events")
    assert kwargs["headers"]["Authorization"] == "Bearer access-token"
    assert kwargs["params"]["maxResults"] == 4
    assert kwargs["params"]["singleEvents"] == "true"


def test_calendar_transport_failure_becomes_actionable_integration_error(monkeypatch):
    integration = GmailIntegration(Settings(google_client_id="client-id"))
    integration._access_token = lambda: "access-token"

    def fail(*_args, **_kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr("brain.integrations.httpx.get", fail)
    with pytest.raises(GmailIntegrationError, match="Calendar is unreachable"):
        integration.calendar_events(days=1)


def test_calendar_malformed_event_is_actionable(monkeypatch):
    integration = GmailIntegration(Settings(google_client_id="client-id"))
    integration._access_token = lambda: "access-token"

    class Response:
        status_code = 200
        is_success = True

        def json(self):
            return {"items": [{"summary": "Bad", "start": None}]}

    monkeypatch.setattr("brain.integrations.httpx.get", lambda *_args, **_kwargs: Response())
    with pytest.raises(GmailIntegrationError, match="invalid Calendar event"):
        integration.calendar_events(days=1)


def test_oauth_transport_failure_is_actionable(monkeypatch):
    from urllib.parse import parse_qs, urlparse

    integration = GmailIntegration(Settings(google_client_id="client-id"))
    state = parse_qs(urlparse(integration.authorization_url()).query)["state"][0]
    monkeypatch.setattr("brain.integrations.httpx.post",
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            httpx.ConnectError("connection refused")))
    with pytest.raises(GmailIntegrationError, match="authorization is unreachable"):
        integration.complete_authorization(state, "auth-code")


def test_oauth_malformed_token_response_is_actionable(monkeypatch):
    from urllib.parse import parse_qs, urlparse

    integration = GmailIntegration(Settings(google_client_id="client-id"))
    state = parse_qs(urlparse(integration.authorization_url()).query)["state"][0]

    class Response:
        is_success = True

        def json(self):
            raise ValueError("invalid JSON")

    monkeypatch.setattr("brain.integrations.httpx.post", lambda *_args, **_kwargs: Response())
    with pytest.raises(GmailIntegrationError, match="invalid authorization response"):
        integration.complete_authorization(state, "auth-code")


def test_refresh_malformed_token_response_is_actionable(monkeypatch):
    import json

    integration = GmailIntegration(Settings(google_client_id="client-id"))
    monkeypatch.setattr("brain.integrations.keyring.get_password", lambda *_args: json.dumps({
        "access_token": "expired", "refresh_token": "refresh", "expires_at": 0,
    }))

    class Response:
        is_success = True

        def json(self):
            return []

    monkeypatch.setattr("brain.integrations.httpx.post", lambda *_args, **_kwargs: Response())
    with pytest.raises(GmailIntegrationError, match="no refreshed access token"):
        integration._access_token()


def test_corrupt_saved_tokens_request_reconnection(monkeypatch):
    monkeypatch.setattr("brain.integrations.keyring.get_password", lambda *_args: "[]")
    integration = GmailIntegration(Settings(google_client_id="client-id"))
    with pytest.raises(GmailIntegrationError, match="Saved Gmail credentials are invalid"):
        integration._access_token()


def test_whatsapp_integration_only_returns_a_reviewable_handoff_link(tmp_path):
    from brain.api import WhatsAppDraftRequest, create_app

    settings = Settings(raw_dir=tmp_path / "raw", tts_engine="off", stt_engine="off")
    app = create_app(settings=settings, engine=object(), tts=object(), stt=object())
    route = next(item for item in app.routes
                 if getattr(item, "path", None) == "/integrations/whatsapp/link")
    result = route.endpoint(WhatsAppDraftRequest(
        phone="15551234567", message="I will be 10 minutes late & will call."))

    assert result == {
        "url": "https://wa.me/15551234567?text=I%20will%20be%2010%20minutes%20late%20%26%20will%20call.",
    }

