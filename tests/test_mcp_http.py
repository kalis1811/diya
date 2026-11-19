import base64
import hashlib
import json
import re
import secrets
from contextlib import contextmanager
from urllib.parse import parse_qs, urlparse

import pytest
from mcp.server.transport_security import TransportSecuritySettings
from starlette.testclient import TestClient

from brain.mcp_http import (
    build_http_app,
    normalize_public_url,
    public_transport_security,
)

PASSWORD = "test-admin-password"
REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"
ISSUER = "http://127.0.0.1:8401"

MCP_HEADERS = {"Accept": "application/json, text/event-stream",
               "Content-Type": "application/json"}


@contextmanager
def http_client(tmp_path, *, public_url=ISSUER, transport_security=None):
    provider, app = build_http_app(
        public_url=public_url,
        password=PASSWORD,
        store_path=tmp_path / "oauth.json",
        transport_security=transport_security or TransportSecuritySettings(
            enable_dns_rebinding_protection=False),
    )
    provider.failure_delay_seconds = 0
    with TestClient(app, base_url=public_url) as client:
        yield provider, client


def register_client(client, *, name="Test Connector"):
    response = client.post("/register", json={
        "redirect_uris": [REDIRECT],
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "client_name": name,
    })
    assert response.status_code == 201, response.text
    return response.json()["client_id"]


def pkce_pair():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize(client, client_id, challenge, *, resource=ISSUER, state="state-1"):
    return client.get("/authorize", params={
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
        "resource": resource,
    }, follow_redirects=False)


def consent_form(client, location):
    page = client.get(location)
    assert page.status_code == 200, page.text
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)
    assert csrf is not None
    return parse_qs(urlparse(location).query)["request"][0], csrf.group(1)


def approve(client, request_id, csrf, *, password=PASSWORD):
    return client.post("/oauth/consent", data={
        "request": request_id, "csrf": csrf,
        "password": password, "action": "approve",
    }, follow_redirects=False)


def exchange_code(client, client_id, code, verifier, *, resource=ISSUER):
    return client.post("/token", data={
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "client_id": client_id,
        "redirect_uri": REDIRECT,
        "resource": resource,
    })


def full_flow(client, *, resource=ISSUER):
    client_id = register_client(client)
    verifier, challenge = pkce_pair()
    authorize_response = authorize(client, client_id, challenge, resource=resource)
    assert authorize_response.status_code == 302, authorize_response.text
    request_id, csrf = consent_form(client, authorize_response.headers["location"])
    approved = approve(client, request_id, csrf)
    assert approved.status_code == 303, approved.text
    code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
    token_response = exchange_code(client, client_id, code, verifier, resource=resource)
    assert token_response.status_code == 200, token_response.text
    return client_id, token_response.json()


def mcp_call(client, token, payload, **headers):
    return client.post("/mcp", headers={
        **MCP_HEADERS, "Authorization": f"Bearer {token}", **headers}, json=payload)


def rpc_body(response):
    if response.headers.get("content-type", "").startswith("text/event-stream"):
        for line in response.text.splitlines():
            if line.startswith("data: "):
                return json.loads(line[6:])
        raise AssertionError(f"No SSE data in {response.text!r}")
    return response.json()


def initialize(client, token):
    response = mcp_call(client, token, {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "pytest", "version": "1"}},
    })
    assert response.status_code == 200, response.text
    assert "result" in rpc_body(response)
    return response


def test_metadata_advertises_issuer_and_resource(tmp_path):
    with http_client(tmp_path) as (_, client):
        metadata = client.get("/.well-known/oauth-authorization-server").json()
        assert metadata["issuer"] == ISSUER
        assert metadata["authorization_endpoint"] == f"{ISSUER}/authorize"
        assert metadata["token_endpoint"] == f"{ISSUER}/token"
        assert metadata["registration_endpoint"] == f"{ISSUER}/register"
        assert "S256" in metadata["code_challenge_methods_supported"]

        resource = client.get("/.well-known/oauth-protected-resource").json()
        assert resource["resource"] == ISSUER
        assert resource["authorization_servers"] == [ISSUER]
        assert resource["scopes_supported"] == ["diya.read"]

        inserted = client.get("/.well-known/oauth-protected-resource/mcp")
        assert inserted.status_code == 200
        assert inserted.json() == resource


def test_registration_is_rate_limited(tmp_path):
    with http_client(tmp_path) as (_, client):
        for _ in range(10):
            register_client(client)
        response = client.post("/register", json={
            "redirect_uris": [REDIRECT],
            "token_endpoint_auth_method": "none",
        })
        assert response.status_code == 429
        assert response.headers["retry-after"] == "60"


def test_full_oauth_flow_and_tools(tmp_path):
    with http_client(tmp_path) as (_, client):
        client_id, tokens = full_flow(client)
        assert tokens["token_type"] == "Bearer"
        assert tokens["scope"] == "diya.read"
        assert tokens["refresh_token"]
        access = tokens["access_token"]

        initialize(client, access)
        listed = mcp_call(client, access,
                          {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        assert listed.status_code == 200, listed.text
        names = {tool["name"] for tool in rpc_body(listed)["result"]["tools"]}
        assert names == {
            "diya_status", "diya_list_knowledge", "diya_ask",
            "sentinel_status", "sentinel_findings", "sentinel_incidents",
            "sentinel_connections", "sentinel_report", "sentinel_scan",
            "sentinel_learning",
        }

        page = client.get("/oauth/consent?request=missing")
        assert page.status_code == 400
        assert "Content-Security-Policy" in page.headers

        stored = (tmp_path / "oauth.json").read_text(encoding="utf-8")
        assert access not in stored
        assert tokens["refresh_token"] not in stored
        assert hashlib.sha256(access.encode()).hexdigest() in stored
        assert client_id in stored


def test_wrong_password_keeps_request_and_locks_out(tmp_path):
    with http_client(tmp_path) as (_, client):
        client_id = register_client(client)
        _, challenge = pkce_pair()
        authorize_response = authorize(client, client_id, challenge)
        request_id, csrf = consent_form(client, authorize_response.headers["location"])

        wrong = approve(client, request_id, csrf, password="not-the-password")
        assert wrong.status_code == 401
        assert "Incorrect password" in wrong.text

        for _ in range(4):
            assert approve(client, request_id, csrf,
                           password="not-the-password").status_code == 401
        assert approve(client, request_id, csrf,
                       password="not-the-password").status_code == 429

        stored = json.loads((tmp_path / "oauth.json").read_text(encoding="utf-8"))
        assert stored["codes"] == {}


def test_consent_requires_matching_csrf(tmp_path):
    with http_client(tmp_path) as (_, client):
        client_id = register_client(client)
        _, challenge = pkce_pair()
        authorize_response = authorize(client, client_id, challenge)
        request_id, csrf = consent_form(client, authorize_response.headers["location"])
        response = client.post("/oauth/consent", data={
            "request": request_id, "csrf": csrf + "x",
            "password": PASSWORD, "action": "approve",
        }, follow_redirects=False)
        assert response.status_code == 400
        assert "expired" in response.text


def test_consent_deny_returns_access_denied(tmp_path):
    with http_client(tmp_path) as (_, client):
        client_id = register_client(client)
        _, challenge = pkce_pair()
        authorize_response = authorize(client, client_id, challenge, state="deny-state")
        location = authorize_response.headers["location"]
        response = client.get(location + "&deny=1", follow_redirects=False)
        assert response.status_code == 303
        query = parse_qs(urlparse(response.headers["location"]).query)
        assert query["error"] == ["access_denied"]
        assert query["state"] == ["deny-state"]
        assert "code" not in query


def test_authorization_rejects_foreign_resource(tmp_path):
    with http_client(tmp_path) as (_, client):
        client_id = register_client(client)
        _, challenge = pkce_pair()
        response = authorize(client, client_id, challenge,
                             resource="https://someone-else.example/mcp")
        assert response.status_code == 302
        query = parse_qs(urlparse(response.headers["location"]).query)
        assert query["error"] == ["invalid_target"]


def test_authorization_accepts_mcp_path_resource(tmp_path):
    with http_client(tmp_path) as (_, client):
        client_id = register_client(client)
        verifier, challenge = pkce_pair()
        response = authorize(client, client_id, challenge, resource=f"{ISSUER}/mcp")
        assert response.status_code == 302
        request_id, csrf = consent_form(client, response.headers["location"])
        approved = approve(client, request_id, csrf)
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
        assert exchange_code(client, client_id, code, verifier).status_code == 200


def test_expired_access_token_is_rejected(tmp_path):
    with http_client(tmp_path) as (provider, client):
        provider.access_ttl_seconds = 0
        _, tokens = full_flow(client)
        response = mcp_call(client, tokens["access_token"], {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        assert response.status_code == 401
        assert "invalid_token" in response.headers["www-authenticate"]


def test_refresh_rotation_invalidates_old_token(tmp_path):
    with http_client(tmp_path) as (_, client):
        client_id, tokens = full_flow(client)
        refreshed = client.post("/token", data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
            "client_id": client_id,
        })
        assert refreshed.status_code == 200, refreshed.text
        new_tokens = refreshed.json()
        assert new_tokens["refresh_token"] != tokens["refresh_token"]
        initialize(client, new_tokens["access_token"])

        reused = client.post("/token", data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
            "client_id": client_id,
        })
        assert reused.status_code == 400
        assert reused.json()["error"] == "invalid_grant"


def test_revocation_blocks_access_and_refresh(tmp_path):
    with http_client(tmp_path) as (_, client):
        client_id, tokens = full_flow(client)
        revoked = client.post("/revoke", data={
            "token": tokens["access_token"], "client_id": client_id,
            "client_secret": ""})
        assert revoked.status_code in {200, 204}
        response = mcp_call(client, tokens["access_token"], {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        assert response.status_code == 401
        refreshed = client.post("/token", data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
            "client_id": client_id,
        })
        assert refreshed.status_code == 400


def test_http_app_does_not_expose_api_routes(tmp_path):
    with http_client(tmp_path) as (_, client):
        assert client.post("/query", json={"question": "hi"}).status_code == 404
        assert client.post("/ingest").status_code == 404
        assert client.get("/health").status_code == 404
        assert client.get("/docs").status_code == 404
        assert client.get("/knowledge").status_code == 404


def test_public_url_validation():
    assert normalize_public_url("https://mcp.example.com/") == "https://mcp.example.com"
    assert normalize_public_url("http://127.0.0.1:8401") == "http://127.0.0.1:8401"
    with pytest.raises(ValueError):
        normalize_public_url("http://mcp.example.com")
    with pytest.raises(ValueError):
        normalize_public_url("https://mcp.example.com/mcp")
    with pytest.raises(ValueError):
        normalize_public_url("https://user:pass@mcp.example.com")


def test_transport_security_accepts_tunnel_host_and_rejects_others(tmp_path):
    settings = public_transport_security("https://mcp.example.com")
    assert "mcp.example.com" in settings.allowed_hosts
    with http_client(tmp_path, public_url="https://mcp.example.com",
                     transport_security=settings) as (_, client):
        _, tokens = full_flow(client, resource="https://mcp.example.com")
        inside = mcp_call(client, tokens["access_token"], {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
        assert inside.status_code == 200
        outside = mcp_call(client, tokens["access_token"], {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            Host="evil.example.com")
        assert outside.status_code == 421
