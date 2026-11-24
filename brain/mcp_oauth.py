"""OAuth 2.1 authorization server for Diya's remote MCP endpoint.

The store only contains SHA-256 hashes of codes and tokens, so copying the file
does not hand over usable credentials. Access is bound to one owner: the consent
step verifies the same admin password Diya's local API already uses.
"""
from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import anyio
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

logger = logging.getLogger(__name__)

SCOPE = "diya.read"
DEFAULT_ACCESS_TTL_SECONDS = 3600
DEFAULT_REFRESH_TTL_SECONDS = 30 * 24 * 3600
DEFAULT_CODE_TTL_SECONDS = 300
PENDING_TTL_SECONDS = 15 * 60
CONSENT_FAILURE_LIMIT = 5
CONSENT_WINDOW_SECONDS = 15 * 60
GLOBAL_FAILURE_LIMIT = 50
MAX_CLIENTS = 200

_SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

_EMPTY_STATE: dict[str, Any] = {
    "version": 1,
    "clients": {},
    "pending": {},
    "codes": {},
    "access": {},
    "refresh": {},
}


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _now() -> float:
    return time.time()


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else None
    if not peer:
        return "unknown"
    # Forwarded headers are only trustworthy when the direct peer is the local
    # cloudflared proxy; a remote peer can set them to anything.
    try:
        trusted_proxy = ipaddress.ip_address(peer).is_loopback
    except ValueError:
        trusted_proxy = False
    if trusted_proxy:
        forwarded = (request.headers.get("cf-connecting-ip")
                     or request.headers.get("x-forwarded-for", "").split(",")[0].strip())
        forwarded = forwarded.strip()
        if forwarded:
            try:
                return str(ipaddress.ip_address(forwarded))
            except ValueError:
                pass
    return peer


class _TokenStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.RLock()
        self.data = self._load()

    def _empty(self) -> dict[str, Any]:
        return {key: value.copy() if isinstance(value, dict) else value
                for key, value in _EMPTY_STATE.items()}

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RuntimeError(
                f"Could not read Diya's MCP token store at {self.path}: {exc}. "
                "Delete the file only if you want every MCP client to reconnect."
            ) from exc
        if not isinstance(raw, dict) or raw.get("version") != 1:
            raise RuntimeError(
                f"Diya's MCP token store at {self.path} has an unsupported format.")
        data = self._empty()
        for section in ("clients", "pending", "codes", "access", "refresh"):
            value = raw.get(section, {})
            if not isinstance(value, dict):
                raise RuntimeError(
                    f"Diya's MCP token store at {self.path} is corrupt in '{section}'.")
            data[section] = value
        return data

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f"{self.path.name}.tmp")
        temporary.write_text(
            json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, self.path)

    def prune(self, now: float) -> None:
        for section in ("pending", "codes", "access", "refresh"):
            entries = self.data[section]
            for key in [k for k, rec in entries.items()
                        if float(rec.get("expires_at", 0)) <= now]:
                del entries[key]

    def active_client_ids(self) -> set[str]:
        return {rec.get("client_id") for rec in
                list(self.data["access"].values()) + list(self.data["refresh"].values())
                if rec.get("client_id")}


class FileOAuthProvider(OAuthAuthorizationServerProvider[
        AuthorizationCode, RefreshToken, AccessToken]):
    """Single-owner OAuth provider backed by a permission-restricted JSON file."""

    def __init__(
        self,
        *,
        store_path: Path,
        password: str,
        issuer_url: str,
        resource_url: str | None = None,
        access_ttl_seconds: int = DEFAULT_ACCESS_TTL_SECONDS,
        refresh_ttl_seconds: int = DEFAULT_REFRESH_TTL_SECONDS,
        code_ttl_seconds: int = DEFAULT_CODE_TTL_SECONDS,
        failure_delay_seconds: float = 0.6,
    ) -> None:
        if len(password) < 10:
            raise ValueError("Diya's admin password must be at least 10 characters.")
        self.store = _TokenStore(store_path)
        self.password = password
        self.issuer_url = issuer_url.rstrip("/")
        self.resource_url = (resource_url or issuer_url).rstrip("/")
        self.access_ttl_seconds = access_ttl_seconds
        self.refresh_ttl_seconds = refresh_ttl_seconds
        self.code_ttl_seconds = code_ttl_seconds
        self.failure_delay_seconds = failure_delay_seconds
        self._failures: dict[str, list[float]] = {}
        self._global_failures: list[float] = []

    # -- client registration -------------------------------------------------

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with self.store.lock:
            raw = self.store.data["clients"].get(client_id)
        if raw is None:
            return None
        try:
            return OAuthClientInformationFull.model_validate(raw)
        except ValueError as exc:
            raise RuntimeError(
                f"Diya's MCP token store has an invalid client record for {client_id}.") from exc

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        now = _now()
        with self.store.lock:
            self.store.prune(now)
            clients = self.store.data["clients"]
            if client_info.client_id not in clients:
                if len(clients) >= MAX_CLIENTS:
                    active = self.store.active_client_ids()
                    removable = sorted(
                        (cid for cid in clients if cid not in active),
                        key=lambda cid: float(clients[cid].get("client_id_issued_at", 0)))
                    if not removable:
                        raise RegistrationError(
                            "invalid_client_metadata",
                            "Too many connected clients. Revoke unused connections first.")
                    del clients[removable[0]]
                clients[client_info.client_id] = client_info.model_dump(
                    mode="json", exclude_none=True)
                self.store.save()
                logger.info("Registered MCP OAuth client %s (%s)",
                            client_info.client_id, client_info.client_name or "unnamed")

    # -- authorization -------------------------------------------------------

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        resource = params.resource or self.resource_url
        if not self._resource_matches(resource):
            raise AuthorizeError(
                "invalid_target",
                "This authorization server only issues tokens for Diya's MCP endpoint.")
        scopes = params.scopes or [SCOPE]
        if SCOPE not in scopes:
            raise AuthorizeError("invalid_scope", f"Only the '{SCOPE}' scope is available.")
        request_id = secrets.token_urlsafe(24)
        with self.store.lock:
            self.store.data["pending"][request_id] = {
                "client_id": client.client_id,
                "redirect_uri": str(params.redirect_uri),
                "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly,
                "code_challenge": params.code_challenge,
                "scopes": scopes,
                "state": params.state,
                "resource": self.resource_url,
                "expires_at": _now() + PENDING_TTL_SECONDS,
            }
            self.store.save()
        return f"{self.issuer_url}/oauth/consent?{urlencode({'request': request_id})}"

    def _resource_matches(self, resource: str) -> bool:
        clean = resource.rstrip("/")
        return clean in {self.resource_url, f"{self.resource_url}/mcp"}

    def _pending(self, request_id: str) -> dict[str, Any] | None:
        if not request_id:
            return None
        with self.store.lock:
            record = self.store.data["pending"].get(request_id)
            if record is None:
                return None
            if float(record.get("expires_at", 0)) <= _now():
                del self.store.data["pending"][request_id]
                self.store.save()
                return None
            return dict(record)

    def _drop_pending(self, request_id: str) -> dict[str, Any] | None:
        with self.store.lock:
            record = self.store.data["pending"].pop(request_id, None)
            if record is None:
                return None
            self.store.save()
            return dict(record)

    # -- consent page --------------------------------------------------------

    async def handle_consent_get(self, request: Request) -> Response:
        request_id = request.query_params.get("request", "")
        if request.query_params.get("deny") == "1":
            return self._deny(request_id)
        pending = self._pending(request_id)
        if pending is None:
            return self._consent_error(
                "This authorization request is no longer valid. "
                "Return to your AI client and start the connection again.")
        csrf = secrets.token_urlsafe(32)
        response = HTMLResponse(
            self._consent_page(request_id, pending, csrf, error=None),
            headers=_SECURITY_HEADERS)
        self._set_csrf_cookie(response, csrf)
        return response

    async def handle_consent_post(self, request: Request) -> Response:
        form = await request.form()
        request_id = str(form.get("request", ""))
        if str(form.get("action", "approve")) == "deny":
            return self._deny(request_id)

        cookie = request.cookies.get("diya_oauth_csrf", "")
        submitted = str(form.get("csrf", ""))
        if (not cookie or not submitted
                or not secrets.compare_digest(cookie.encode("utf-8"),
                                              submitted.encode("utf-8"))):
            return self._consent_error(
                "The authorization form expired. Return to your AI client and try again.")

        pending = self._pending(request_id)
        if pending is None:
            return self._consent_error(
                "This authorization request is no longer valid. "
                "Return to your AI client and start the connection again.")

        address = _client_ip(request)
        if self._is_rate_limited(address):
            return self._consent_error(
                "Too many incorrect attempts. Wait 15 minutes before trying again.",
                status_code=429)

        supplied = str(form.get("password", ""))
        if not supplied or not secrets.compare_digest(
                supplied.encode("utf-8"), self.password.encode("utf-8")):
            self._record_failure(address)
            if self.failure_delay_seconds > 0:
                await anyio.sleep(self.failure_delay_seconds)
            logger.warning("Rejected MCP consent attempt from %s for client %s",
                           address, pending.get("client_id"))
            response = HTMLResponse(
                self._consent_page(request_id, pending, cookie,
                                   error="Incorrect password."),
                status_code=401, headers=_SECURITY_HEADERS)
            self._set_csrf_cookie(response, cookie)
            return response

        self._failures.pop(address, None)
        self._global_failures.clear()
        record = self._drop_pending(request_id)
        if record is None:
            return self._consent_error(
                "This authorization request was already used. Start the connection again.")

        code = secrets.token_urlsafe(32)
        with self.store.lock:
            self.store.prune(_now())
            self.store.data["codes"][_hash(code)] = {
                "client_id": record["client_id"],
                "scopes": record["scopes"],
                "expires_at": _now() + self.code_ttl_seconds,
                "code_challenge": record["code_challenge"],
                "redirect_uri": record["redirect_uri"],
                "redirect_uri_provided_explicitly": record["redirect_uri_provided_explicitly"],
                "resource": record["resource"],
                "subject": "owner",
            }
            self.store.save()
        logger.info("Authorized MCP client %s", record["client_id"])
        target = construct_redirect_uri(
            record["redirect_uri"], code=code, state=record["state"])
        return RedirectResponse(target, status_code=303,
                                headers={"Cache-Control": "no-store"})

    def _deny(self, request_id: str) -> Response:
        record = self._drop_pending(request_id)
        if record is None:
            return self._consent_error(
                "This authorization request is no longer valid.")
        target = construct_redirect_uri(
            record["redirect_uri"], error="access_denied", state=record["state"])
        return RedirectResponse(target, status_code=303,
                                headers={"Cache-Control": "no-store"})

    def _is_rate_limited(self, address: str) -> bool:
        cutoff = _now() - CONSENT_WINDOW_SECONDS
        recent = [stamp for stamp in self._failures.get(address, []) if stamp > cutoff]
        if recent:
            self._failures[address] = recent
        else:
            self._failures.pop(address, None)
        self._global_failures = [
            stamp for stamp in self._global_failures if stamp > cutoff]
        return (len(recent) >= CONSENT_FAILURE_LIMIT
                or len(self._global_failures) >= GLOBAL_FAILURE_LIMIT)

    def _record_failure(self, address: str) -> None:
        stamp = _now()
        self._failures.setdefault(address, []).append(stamp)
        self._global_failures.append(stamp)

    def _set_csrf_cookie(self, response: Response, value: str) -> None:
        response.set_cookie(
            "diya_oauth_csrf", value, max_age=600, httponly=True,
            samesite="lax", secure=self.issuer_url.startswith("https://"),
            path="/oauth/consent")

    def _consent_error(self, message: str, *, status_code: int = 400) -> HTMLResponse:
        body = _page("Diya authorization", f"""
      <div class="card">
        <p class="eyebrow">Diya // remote MCP</p>
        <h1>Authorization unavailable</h1>
        <p class="lede">{html.escape(message)}</p>
      </div>""")
        return HTMLResponse(body, status_code=status_code, headers=_SECURITY_HEADERS)

    def _consent_page(
        self, request_id: str, pending: dict[str, Any], csrf: str, *, error: str | None
    ) -> str:
        client_name = "An AI client"
        with self.store.lock:
            raw = self.store.data["clients"].get(pending.get("client_id", ""), {})
        if raw.get("client_name"):
            client_name = str(raw["client_name"])
        redirect_host = ""
        try:
            redirect_host = str(AnyUrl(pending.get("redirect_uri", ""))) if pending.get(
                "redirect_uri") else ""
        except ValueError:
            redirect_host = str(pending.get("redirect_uri", ""))
        error_block = f'<p class="error">{html.escape(error)}</p>' if error else ""
        body = _page("Authorize " + client_name, f"""
      <div class="card">
        <p class="eyebrow">Diya // remote MCP</p>
        <h1>Authorize access</h1>
        <p class="lede"><strong>{html.escape(client_name)}</strong> wants read-only access
        to Diya's local knowledge, saved memories, and Sentinel reports.</p>
        <ul class="scope">
          <li>Diya can return answers, source names, saved-memory matches, and host security
              details such as findings, incidents, and network connections.</li>
          <li>The client can request a local Sentinel scan; resulting findings are saved by Diya.</li>
          <li>MCP chat cannot read the calendar, search the web, create email drafts, save memories,
              create reminders, open websites, or change Diya settings or files.</li>
          <li>You can revoke access at any time by deleting
              <code>data/secrets/mcp_oauth.json</code> and reconnecting.</li>
        </ul>
        {error_block}
        <form method="post" action="/oauth/consent" autocomplete="off">
          <input type="hidden" name="request" value="{html.escape(request_id)}">
          <input type="hidden" name="csrf" value="{html.escape(csrf)}">
          <label for="password">Diya owner password</label>
          <input id="password" name="password" type="password"
                 autocomplete="current-password" required autofocus>
          <div class="actions">
            <button class="deny" type="submit" name="action" value="deny"
                    formnovalidate>Deny</button>
            <button class="approve" type="submit" name="action" value="approve">
              Authorize</button>
          </div>
        </form>
        <p class="meta">{html.escape(redirect_host)}</p>
      </div>""")
        return body

    # -- authorization codes -------------------------------------------------

    def _load_code(self, client_id: str, code: str) -> dict[str, Any] | None:
        with self.store.lock:
            record = self.store.data["codes"].get(_hash(code))
            if record is None or record.get("client_id") != client_id:
                return None
            if float(record.get("expires_at", 0)) <= _now():
                del self.store.data["codes"][_hash(code)]
                self.store.save()
                return None
            return dict(record)

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        record = self._load_code(client.client_id, authorization_code)
        if record is None:
            return None
        return AuthorizationCode(
            code=authorization_code,
            scopes=list(record["scopes"]),
            expires_at=float(record["expires_at"]),
            client_id=client.client_id,
            code_challenge=str(record["code_challenge"]),
            redirect_uri=AnyUrl(record["redirect_uri"]),
            redirect_uri_provided_explicitly=bool(
                record["redirect_uri_provided_explicitly"]),
            resource=record.get("resource"),
            subject=record.get("subject"),
        )

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        record = self._load_code(client.client_id, authorization_code.code)
        if record is None:
            raise TokenError("invalid_grant", "The authorization code is invalid or expired.")
        with self.store.lock:
            self.store.data["codes"].pop(_hash(authorization_code.code), None)
            self.store.save()
        return self._issue_tokens(
            client_id=client.client_id,
            scopes=list(record["scopes"]),
            resource=record.get("resource") or self.resource_url,
            subject=record.get("subject"),
            family=secrets.token_urlsafe(18),
        )

    # -- refresh tokens ------------------------------------------------------

    def _load_refresh(self, client_id: str, token: str) -> dict[str, Any] | None:
        with self.store.lock:
            record = self.store.data["refresh"].get(_hash(token))
            if record is None or record.get("client_id") != client_id:
                return None
            if float(record.get("expires_at", 0)) <= _now():
                del self.store.data["refresh"][_hash(token)]
                self.store.save()
                return None
            return dict(record)

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        record = self._load_refresh(client.client_id, refresh_token)
        if record is None:
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=client.client_id,
            scopes=list(record["scopes"]),
            expires_at=int(record["expires_at"]),
            resource=record.get("resource"),
            subject=record.get("subject"),
        )

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        record = self._load_refresh(client.client_id, refresh_token.token)
        if record is None:
            raise TokenError("invalid_grant", "The refresh token is invalid or expired.")
        granted = list(record["scopes"])
        if scopes:
            if not set(scopes).issubset(set(granted)):
                raise TokenError("invalid_scope", "The refresh request asked for a new scope.")
            granted = list(scopes)
        with self.store.lock:
            self.store.data["refresh"].pop(_hash(refresh_token.token), None)
            self.store.save()
        return self._issue_tokens(
            client_id=client.client_id,
            scopes=granted,
            resource=record.get("resource") or self.resource_url,
            subject=record.get("subject"),
            family=record.get("family") or secrets.token_urlsafe(18),
        )

    # -- access tokens -------------------------------------------------------

    def _issue_tokens(
        self, *, client_id: str, scopes: list[str], resource: str,
        subject: str | None, family: str,
    ) -> OAuthToken:
        access = secrets.token_urlsafe(32)
        refresh = secrets.token_urlsafe(32)
        now = _now()
        with self.store.lock:
            self.store.prune(now)
            self.store.data["access"][_hash(access)] = {
                "client_id": client_id,
                "scopes": scopes,
                "expires_at": now + self.access_ttl_seconds,
                "resource": resource,
                "subject": subject,
                "family": family,
            }
            self.store.data["refresh"][_hash(refresh)] = {
                "client_id": client_id,
                "scopes": scopes,
                "expires_at": now + self.refresh_ttl_seconds,
                "resource": resource,
                "subject": subject,
                "family": family,
            }
            self.store.save()
        return OAuthToken(
            access_token=access,
            token_type="Bearer",
            expires_in=self.access_ttl_seconds,
            scope=" ".join(scopes),
            refresh_token=refresh,
        )

    async def load_access_token(self, token: str) -> AccessToken | None:
        with self.store.lock:
            record = self.store.data["access"].get(_hash(token))
            if record is None:
                return None
            if float(record.get("expires_at", 0)) <= _now():
                del self.store.data["access"][_hash(token)]
                self.store.save()
                return None
            snapshot = dict(record)
        return AccessToken(
            token=token,
            client_id=snapshot["client_id"],
            scopes=list(snapshot["scopes"]),
            expires_at=int(snapshot["expires_at"]),
            resource=snapshot.get("resource"),
            subject=snapshot.get("subject"),
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        with self.store.lock:
            for section in ("access", "refresh"):
                record = self.store.data[section].get(_hash(token.token))
                if record is None:
                    continue
                family = record.get("family")
                for key in [k for k, rec in self.store.data[section].items()
                            if family and rec.get("family") == family]:
                    del self.store.data[section][key]
                if family:
                    for other in ("access", "refresh"):
                        for key in [k for k, rec in self.store.data[other].items()
                                    if rec.get("family") == family]:
                            del self.store.data[other][key]
                self.store.save()
                return


def _page(title: str, content: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{html.escape(title)}</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: radial-gradient(900px 600px at 15% 0%, #2a2140, #100d18 60%);
         font-family: "Segoe UI", system-ui, sans-serif; color: #f3eef7; padding: 24px; }}
  .card {{ width: min(520px, 100%); background: #1b1624; border: 1px solid #3a3148;
           border-radius: 20px; padding: 32px; box-shadow: 0 24px 60px rgba(0,0,0,.45); }}
  .eyebrow {{ margin: 0 0 10px; font: 11px ui-monospace, Consolas, monospace;
              letter-spacing: .18em; text-transform: uppercase; color: #c9a96a; }}
  h1 {{ margin: 0 0 12px; font-size: 26px; font-weight: 600; letter-spacing: -.02em; }}
  .lede {{ margin: 0 0 18px; line-height: 1.5; color: #cfc6da; }}
  .scope {{ margin: 0 0 20px; padding-left: 20px; color: #b7adc6; font-size: 14px;
            line-height: 1.6; }}
  .scope code {{ font: 12px ui-monospace, Consolas, monospace; color: #e7d7b0; }}
  .error {{ margin: 0 0 16px; padding: 10px 12px; border-radius: 10px;
            background: #3a1f28; border: 1px solid #6b3344; color: #ffc9d4; }}
  label {{ display: block; margin-bottom: 8px; font-size: 13px; color: #cfc6da; }}
  input[type=password] {{ width: 100%; padding: 12px 14px; border-radius: 12px;
      border: 1px solid #4a3f5c; background: #120f1a; color: #f3eef7; font-size: 16px; }}
  input[type=password]:focus {{ outline: 2px solid #c9a96a; outline-offset: 1px; }}
  .actions {{ display: flex; gap: 12px; margin-top: 20px; }}
  button {{ flex: 1; padding: 12px 16px; border-radius: 999px; font-size: 15px;
            cursor: pointer; border: 1px solid transparent; }}
  .approve {{ background: #c9a96a; color: #1b1624; font-weight: 600; }}
  .deny {{ background: transparent; color: #cfc6da; border-color: #4a3f5c; }}
  .meta {{ margin: 18px 0 0; font: 11px ui-monospace, Consolas, monospace;
           color: #7d728f; overflow-wrap: anywhere; }}
</style>
</head>
<body>
  <main class="card-wrap">{content}</main>
</body>
</html>"""
