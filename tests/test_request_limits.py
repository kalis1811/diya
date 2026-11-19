"""Conservative in-process throttles protect the expensive local endpoints."""
import brain.api as api_module
from brain.sentinel.engine import SentinelEngine
from brain.sentinel.store import SentinelStore

from test_api import FakeEngine, make_client


def test_chat_limit_returns_429_with_retry_after(monkeypatch):
    monkeypatch.setattr(api_module, "CHAT_RATE_LIMIT", (3, 60))
    client = make_client(engine=FakeEngine())
    for _ in range(3):
        assert client.post("/query", json={"question": "hello"}).status_code == 200
    blocked = client.post("/query", json={"question": "hello"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1


def test_plain_and_streaming_chat_share_one_bucket(monkeypatch):
    monkeypatch.setattr(api_module, "CHAT_RATE_LIMIT", (2, 60))
    client = make_client(engine=FakeEngine())
    assert client.post("/query", json={"question": "hello"}).status_code == 200
    assert client.post("/query/stream",
                       json={"question": "hello"}).status_code == 200
    assert client.post("/query/stream",
                       json={"question": "hello"}).status_code == 429


def test_manual_scan_limit_stops_before_running_the_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(api_module, "SENTINEL_SCAN_RATE_LIMIT", (1, 60))
    sentinel = SentinelEngine(SentinelStore(tmp_path / "sentinel"))
    calls = []

    def fake_scan_once():
        calls.append(True)
        return {"status": "ok", "findings": [], "incidents": [], "sources": {}}

    sentinel.scan_once = fake_scan_once
    client = make_client(engine=FakeEngine(), sentinel=sentinel)
    assert client.post("/sentinel/scan").status_code == 200
    assert client.post("/sentinel/scan").status_code == 429
    assert calls == [True]
