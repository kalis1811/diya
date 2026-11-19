"""Serve Diya's MCP tools over authenticated Streamable HTTP.

Only the MCP transport and OAuth endpoints listen here (default
127.0.0.1:8401). The API, ingest, admin, and database routes stay on 8400, so a
tunnel pointed at this port cannot reach them.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from mcp.server.auth.settings import (
    AuthSettings,
    ClientRegistrationOptions,
    RevocationOptions,
)
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from brain.config import get_settings
from brain.mcp_oauth import SCOPE, FileOAuthProvider
from brain.mcp_server import build_server

logger = logging.getLogger(__name__)

MCP_PATH = "/mcp"
CONSENT_PATH = "/oauth/consent"
REGISTRATION_LIMIT = 10
REGISTRATION_WINDOW_SECONDS = 60


class _RegistrationRateLimiter:
    """Dynamic client registration is public by design; keep it from filling the store."""

    def __init__(self, app: ASGIApp, limit: int = REGISTRATION_LIMIT,
                 window_seconds: int = REGISTRATION_WINDOW_SECONDS) -> None:
        self.app = app
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (scope["type"] != "http" or scope.get("path") != "/register"
                or scope.get("method") != "POST"):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        address = (headers.get("cf-connecting-ip")
                   or (scope.get("client")[0] if scope.get("client") else "unknown"))
        now = time.time()
        with self._lock:
            if len(self._hits) > 1000:
                cutoff = now - self.window_seconds
                self._hits = {key: filtered for key, stamps in self._hits.items()
                              if (filtered := [stamp for stamp in stamps if stamp > cutoff])}
            recent = [stamp for stamp in self._hits.get(address, [])
                      if stamp > now - self.window_seconds]
            if len(recent) >= self.limit:
                response = JSONResponse(
                    {"error": "temporarily_unavailable",
                     "error_description": "Too many client registrations. Try again shortly."},
                    status_code=429,
                    headers={"Retry-After": str(self.window_seconds)})
                await response(scope, receive, send)
                return
            recent.append(now)
            self._hits[address] = recent
        await self.app(scope, receive, send)


def normalize_public_url(raw: str) -> str:
    parsed = urlparse(raw.strip())
    if not parsed.scheme or not parsed.netloc:
        raise ValueError("BRAIN_MCP_PUBLIC_URL must be an absolute URL, for example https://mcp.example.com")
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("BRAIN_MCP_PUBLIC_URL must use https (http is allowed only for localhost).")
    if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("BRAIN_MCP_PUBLIC_URL must use https unless it points at localhost.")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("BRAIN_MCP_PUBLIC_URL must be an origin only, with no path or query.")
    if parsed.username or parsed.password:
        raise ValueError("BRAIN_MCP_PUBLIC_URL must not contain credentials.")
    return f"{parsed.scheme}://{parsed.netloc}"


def public_transport_security(public_url: str) -> TransportSecuritySettings:
    origin = urlparse(public_url)
    host = origin.netloc
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[host, f"{host}:*", "127.0.0.1:*", "localhost:*", "[::1]:*"],
        allowed_origins=[
            public_url,
            "https://chatgpt.com",
            "https://chat.openai.com",
            "https://claude.ai",
            "https://claude.com",
            "http://localhost:*",
            "http://127.0.0.1:*",
        ],
    )


def build_http_app(
    *,
    public_url: str,
    password: str,
    store_path: Path,
    transport_security: TransportSecuritySettings | None = None,
) -> tuple[FileOAuthProvider, Starlette]:
    issuer = normalize_public_url(public_url)
    provider = FileOAuthProvider(
        store_path=store_path,
        password=password,
        issuer_url=issuer,
        resource_url=issuer,
    )
    auth = AuthSettings(
        issuer_url=issuer,
        resource_server_url=issuer,
        validate_token_resource=True,
        required_scopes=[SCOPE],
        client_registration_options=ClientRegistrationOptions(
            enabled=True,
            valid_scopes=[SCOPE],
            default_scopes=[SCOPE],
        ),
        revocation_options=RevocationOptions(enabled=True),
    )
    server = build_server(auth=auth, auth_server_provider=provider)
    server.custom_route(CONSENT_PATH, methods=["GET"])(provider.handle_consent_get)
    server.custom_route(CONSENT_PATH, methods=["POST"])(provider.handle_consent_post)

    async def protected_resource_metadata(_request):
        # RFC 9728 path-inserted form for the /mcp resource; some clients try it first.
        return JSONResponse(
            {
                "resource": issuer,
                "authorization_servers": [issuer],
                "scopes_supported": [SCOPE],
                "bearer_methods_supported": ["header"],
            },
            headers={"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"})

    server.custom_route(
        "/.well-known/oauth-protected-resource/mcp", methods=["GET"]
    )(protected_resource_metadata)
    app = server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        transport_security=transport_security or public_transport_security(issuer),
    )
    app.add_middleware(_RegistrationRateLimiter)
    return provider, app


def run_http() -> None:
    settings = get_settings()
    public_url = settings.mcp_public_url.strip()
    if not public_url:
        raise SystemExit(
            "BRAIN_MCP_PUBLIC_URL is required for the HTTP transport. "
            "Set it to the tunnel hostname, for example https://mcp.example.com.")
    try:
        issuer = normalize_public_url(public_url)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if settings.mcp_http_host not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("BRAIN_MCP_HTTP_HOST must stay on loopback; expose it with the tunnel.")
    if len(settings.admin_password) < 10:
        raise SystemExit(
            "Diya's admin password is not configured. Set BRAIN_ADMIN_PASSWORD "
            "(at least 10 characters), then restart the MCP server.")

    _, app = build_http_app(
        public_url=issuer,
        password=settings.admin_password,
        store_path=settings.mcp_oauth_store,
    )
    logger.info(
        "Diya remote MCP listening on http://%s:%s%s (issuer %s)",
        settings.mcp_http_host, settings.mcp_http_port, MCP_PATH, issuer)
    uvicorn.run(
        app,
        host=settings.mcp_http_host,
        port=settings.mcp_http_port,
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
        log_level="info",
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_http()
