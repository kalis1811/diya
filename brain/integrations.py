"""Local Gmail OAuth and API support. Tokens are held in the OS keyring."""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import secrets
import time
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
from threading import Lock
from urllib.parse import urlencode

import httpx
import keyring

from brain.config import Settings

_KEYRING_SERVICE = "Diya Gmail"
_KEYRING_USERNAME = "oauth-tokens"
_GOOGLE_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly "
    "https://www.googleapis.com/auth/gmail.compose "
    "https://www.googleapis.com/auth/calendar.readonly"
)
_GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
_GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
_CALENDAR_API = "https://www.googleapis.com/calendar/v3"
_CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"


class GmailIntegrationError(RuntimeError):
    pass


@dataclass
class _PendingOAuth:
    verifier: str
    expires_at: float


class GmailIntegration:
    """Single-owner Gmail integration, intended for a local Diya server."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._pending: dict[str, _PendingOAuth] = {}
        self._lock = Lock()

    @property
    def configured(self) -> bool:
        return bool(self.settings.google_client_id.strip())

    def authorization_url(self) -> str:
        if not self.configured:
            raise GmailIntegrationError("Set BRAIN_GOOGLE_CLIENT_ID in .env first.")
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        with self._lock:
            now = time.time()
            self._pending = {key: pending for key, pending in self._pending.items()
                             if pending.expires_at > now}
            self._pending[state] = _PendingOAuth(verifier, now + 600)
        return _GOOGLE_AUTH + "?" + urlencode({
            "client_id": self.settings.google_client_id.strip(),
            "redirect_uri": self.settings.google_oauth_redirect,
            "response_type": "code",
            "scope": _GOOGLE_SCOPES,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })

    def complete_authorization(self, state: str, code: str) -> None:
        with self._lock:
            pending = self._pending.pop(state, None)
        if pending is None or pending.expires_at <= time.time():
            raise GmailIntegrationError("Gmail authorization expired. Start again from Diya.")
        token_request = {
            "client_id": self.settings.google_client_id.strip(),
            "code": code,
            "code_verifier": pending.verifier,
            "redirect_uri": self.settings.google_oauth_redirect,
            "grant_type": "authorization_code",
        }
        if self.settings.google_client_secret.strip():
            token_request["client_secret"] = self.settings.google_client_secret.strip()
        try:
            response = httpx.post(_GOOGLE_TOKEN, data=token_request, timeout=20)
        except httpx.HTTPError as exc:
            raise GmailIntegrationError(
                "Google authorization is unreachable. Check the internet connection and try again.") from exc
        if not response.is_success:
            # Google returns an OAuth error object for token exchange failures.
            # Surface only its human-readable error fields; never include the
            # submitted authorization code, verifier, or response body.
            try:
                error_data = response.json()
            except (ValueError, json.JSONDecodeError):
                error_data = {}
            error_code = error_data.get("error") if isinstance(error_data, dict) else None
            description = error_data.get("error_description") if isinstance(error_data, dict) else None
            if isinstance(error_code, str) and error_code:
                detail = error_code[:80]
                if isinstance(description, str) and description:
                    detail += f": {description[:240]}"
                raise GmailIntegrationError(
                    f"Google token exchange failed ({detail}). Start a fresh connection from Diya."
                )
            raise GmailIntegrationError(
                f"Google token exchange failed (HTTP {response.status_code}). "
                "Start a fresh connection from Diya."
            )
        try:
            token = response.json()
        except ValueError as exc:
            raise GmailIntegrationError("Google returned an invalid authorization response.") from exc
        if not isinstance(token, dict) or not token.get("access_token"):
            raise GmailIntegrationError("Google returned no Gmail access token.")
        try:
            token["expires_at"] = time.time() + int(token.get("expires_in", 3600))
        except (TypeError, ValueError) as exc:
            raise GmailIntegrationError("Google returned an invalid authorization expiry.") from exc
        self._save_tokens(token)

    def disconnect(self) -> None:
        try:
            keyring.delete_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
        except keyring.errors.PasswordDeleteError:
            pass

    def _load_tokens(self) -> dict | None:
        raw = keyring.get_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
        if not raw:
            return None
        try:
            tokens = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise GmailIntegrationError(
                "Saved Gmail credentials are invalid. Reconnect Gmail from Diya.") from exc
        if not isinstance(tokens, dict):
            raise GmailIntegrationError(
                "Saved Gmail credentials are invalid. Reconnect Gmail from Diya.")
        return tokens

    def _save_tokens(self, tokens: dict) -> None:
        try:
            keyring.set_password(_KEYRING_SERVICE, _KEYRING_USERNAME,
                                 json.dumps(tokens, separators=(",", ":")))
        except Exception as exc:
            raise GmailIntegrationError(
                "Diya could not save Gmail credentials to the Windows Credential Manager."
            ) from exc

    def _access_token(self) -> str:
        if not self.configured:
            raise GmailIntegrationError("Set BRAIN_GOOGLE_CLIENT_ID in .env first.")
        try:
            tokens = self._load_tokens()
        except GmailIntegrationError:
            raise
        except Exception as exc:
            raise GmailIntegrationError("Diya could not access the system credential store.") from exc
        if not tokens:
            raise GmailIntegrationError("Connect Gmail from Diya before using email features.")
        if float(tokens.get("expires_at", 0)) <= time.time() + 60:
            refresh_token = tokens.get("refresh_token")
            if not refresh_token:
                raise GmailIntegrationError("Gmail authorization expired. Reconnect Gmail.")
            token_request = {
                "client_id": self.settings.google_client_id.strip(),
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
            if self.settings.google_client_secret.strip():
                token_request["client_secret"] = self.settings.google_client_secret.strip()
            try:
                response = httpx.post(_GOOGLE_TOKEN, data=token_request, timeout=20)
            except httpx.HTTPError as exc:
                raise GmailIntegrationError(
                    "Google authorization is unreachable. Check the internet connection and try again.") from exc
            if not response.is_success:
                raise GmailIntegrationError("Gmail authorization expired. Reconnect Gmail.")
            try:
                new_tokens = response.json()
            except ValueError as exc:
                raise GmailIntegrationError(
                    "Google returned an invalid authorization response. Reconnect Gmail.") from exc
            if not isinstance(new_tokens, dict) or not new_tokens.get("access_token"):
                raise GmailIntegrationError(
                    "Google returned no refreshed access token. Reconnect Gmail.")
            try:
                tokens["expires_at"] = time.time() + int(new_tokens.get("expires_in", 3600))
            except (TypeError, ValueError) as exc:
                raise GmailIntegrationError(
                    "Google returned an invalid authorization expiry. Reconnect Gmail.") from exc
            tokens["access_token"] = new_tokens["access_token"]
            self._save_tokens(tokens)
        return tokens["access_token"]

    def _request(self, method: str, path: str, *, params=None, json_body=None) -> dict:
        try:
            response = httpx.request(
                method, f"{_GMAIL_API}/{path}",
                headers={"Authorization": f"Bearer {self._access_token()}"},
                params=params, json=json_body, timeout=25,
            )
        except httpx.HTTPError as exc:
            raise GmailIntegrationError(
                "Google services are unreachable. Check the internet connection and try again.") from exc
        if response.status_code == 401:
            raise GmailIntegrationError("Gmail authorization expired. Reconnect Gmail.")
        if response.status_code == 403:
            raise GmailIntegrationError("Google denied this Gmail request. Check account access and OAuth setup.")
        if not response.is_success:
            raise GmailIntegrationError("Gmail could not complete the request.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise GmailIntegrationError("Google returned an invalid Gmail response.") from exc
        if not isinstance(payload, dict):
            raise GmailIntegrationError("Google returned an invalid Gmail response.")
        return payload

    def status(self) -> dict:
        result = {"configured": self.configured, "connected": False, "email": None}
        if not self.configured:
            result["setup"] = "Set BRAIN_GOOGLE_CLIENT_ID in .env."
            return result
        try:
            tokens = self._load_tokens()
        except Exception:
            result["setup"] = "System credential store is unavailable."
            return result
        if not tokens:
            result["setup"] = "Connect Gmail to enable search and drafts."
            result["calendar"] = {"authorized": False, "setup": "Connect your Google account."}
            return result
        granted_scopes = set(str(tokens.get("scope", "")).split())
        calendar_authorized = _CALENDAR_SCOPE in granted_scopes
        result["calendar"] = {
            "authorized": calendar_authorized,
            "setup": None if calendar_authorized else "Reconnect Google to grant read-only Calendar access.",
        }
        try:
            profile = self._request("GET", "profile")
            result.update(connected=True, email=profile.get("emailAddress"))
        except GmailIntegrationError as exc:
            result["setup"] = str(exc)
        return result

    def search(self, query: str, limit: int = 10) -> list[dict]:
        listed = self._request("GET", "messages", params={"q": query, "maxResults": limit})
        result = []
        for item in listed.get("messages", []):
            message = self._request("GET", f"messages/{item['id']}", params={
                "format": "metadata", "metadataHeaders": ["From", "To", "Subject", "Date"],
            })
            headers = {header["name"].lower(): header["value"]
                       for header in message.get("payload", {}).get("headers", [])}
            result.append({
                "id": item["id"], "thread_id": item.get("threadId"),
                "from": headers.get("from", ""), "to": headers.get("to", ""),
                "subject": headers.get("subject", "(no subject)"),
                "date": headers.get("date", ""), "snippet": message.get("snippet", ""),
            })
        return result

    def get_message(self, message_id: str) -> dict:
        message = self._request("GET", f"messages/{message_id}", params={"format": "full"})
        payload = message.get("payload", {})
        headers = {item["name"].lower(): item["value"]
                   for item in payload.get("headers", []) if item.get("name")}
        plain, markup = [], []

        def collect(part: dict) -> None:
            body_data = part.get("body", {}).get("data")
            if body_data:
                try:
                    decoded = base64.urlsafe_b64decode(body_data + "=" * (-len(body_data) % 4)).decode(
                        "utf-8", errors="replace")
                except (ValueError, TypeError):
                    decoded = ""
                mime = part.get("mimeType", "").lower()
                if mime == "text/plain":
                    plain.append(decoded)
                elif mime == "text/html":
                    markup.append(decoded)
            for child in part.get("parts", []):
                collect(child)

        collect(payload)
        body = "\n".join(plain).strip()
        if not body and markup:
            body = html.unescape(re.sub(r"<[^>]*>", " ", " ".join(markup)))
            body = re.sub(r"\s+", " ", body).strip()
        return {
            "id": message_id,
            "from": headers.get("from", ""),
            "to": headers.get("to", ""),
            "subject": headers.get("subject", "(no subject)"),
            "date": headers.get("date", ""),
            "body": body[:30000],
        }

    def calendar_events(self, *, days: int = 7, limit: int = 20) -> list[dict]:
        token = self._access_token()
        headers = {"Authorization": f"Bearer {token}"}
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        until = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + days * 86400))
        try:
            response = httpx.get(
                f"{_CALENDAR_API}/calendars/primary/events",
                headers=headers,
                params={"timeMin": now, "timeMax": until, "singleEvents": "true",
                        "orderBy": "startTime", "maxResults": limit},
                timeout=25,
            )
        except httpx.HTTPError as exc:
            raise GmailIntegrationError(
                "Google Calendar is unreachable. Check the internet connection and try again.") from exc
        if response.status_code == 401:
            raise GmailIntegrationError("Google authorization expired. Reconnect Google.")
        if response.status_code == 403:
            raise GmailIntegrationError(
                "Google Calendar access was denied. Enable the Calendar API in Google Cloud and reconnect Google."
            )
        if not response.is_success:
            raise GmailIntegrationError("Google Calendar could not complete the request.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise GmailIntegrationError("Google returned an invalid Calendar response.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("items", []), list):
            raise GmailIntegrationError("Google returned an invalid Calendar response.")
        events = payload.get("items", [])
        if any(not isinstance(event, dict) for event in events):
            raise GmailIntegrationError("Google returned an invalid Calendar event.")
        normalized = []
        for event in events:
            start = event.get("start")
            end = event.get("end") or {}
            if (not isinstance(start, dict)
                    or not (start.get("dateTime") or start.get("date"))
                    or not isinstance(end, dict)):
                raise GmailIntegrationError("Google returned an invalid Calendar event.")
            description = event.get("description", "")
            normalized.append({
                "id": event.get("id"),
                "title": event.get("summary", "(untitled event)"),
                "start": start.get("dateTime") or start.get("date"),
                "end": end.get("dateTime") or end.get("date"),
                "location": event.get("location", ""),
                "description": description[:1200] if isinstance(description, str) else "",
            })
        return normalized

    def create_draft(self, to: str, subject: str, body: str) -> dict:
        mail = EmailMessage()
        mail["To"] = to
        mail["Subject"] = subject
        mail.set_content(body)
        raw = base64.urlsafe_b64encode(mail.as_bytes(policy=SMTP)).decode("ascii")
        draft = self._request("POST", "drafts", json_body={"message": {"raw": raw}})
        if not draft.get("id"):
            raise GmailIntegrationError("Google did not confirm the email draft was saved.")
        return {"id": draft.get("id"), "message": "Draft saved in Gmail. Diya did not send it."}
