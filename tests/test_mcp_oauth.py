from starlette.requests import Request

from brain.mcp_oauth import _client_ip


def make_request(peer: str | None, headers: dict[str, str] | None = None) -> Request:
    raw_headers = [
        (name.lower().encode("latin-1"), value.encode("latin-1"))
        for name, value in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/oauth/consent",
        "raw_path": b"/oauth/consent",
        "query_string": b"",
        "headers": raw_headers,
        "server": ("127.0.0.1", 8401),
    }
    if peer is not None:
        scope["client"] = (peer, 54321)
    return Request(scope)


def test_forwarded_headers_from_loopback_proxy_are_trusted():
    request = make_request("127.0.0.1", {"cf-connecting-ip": "203.0.113.7"})
    assert _client_ip(request) == "203.0.113.7"


def test_x_forwarded_for_from_loopback_proxy_uses_first_hop():
    request = make_request(
        "127.0.0.1", {"x-forwarded-for": "198.51.100.9, 10.0.0.1"})
    assert _client_ip(request) == "198.51.100.9"


def test_forwarded_headers_from_remote_peer_are_ignored():
    request = make_request("192.168.1.50", {"cf-connecting-ip": "203.0.113.7"})
    assert _client_ip(request) == "192.168.1.50"


def test_invalid_forwarded_value_falls_back_to_peer():
    request = make_request("127.0.0.1", {"cf-connecting-ip": "not-an-ip"})
    assert _client_ip(request) == "127.0.0.1"


def test_missing_client_is_reported_as_unknown():
    request = make_request(None, {"cf-connecting-ip": "203.0.113.7"})
    assert _client_ip(request) == "unknown"
