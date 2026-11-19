import asyncio

import pytest
from mcp.server.mcpserver.exceptions import ToolError

import brain.mcp_server as mcp_server


@pytest.fixture
def recorded(monkeypatch):
    calls = []
    responses = {}

    async def fake_request(path, *, method="GET", payload=None):
        calls.append({"path": path, "method": method, "payload": payload})
        for prefix, response in responses.items():
            if path.startswith(prefix):
                return response
        return {}

    monkeypatch.setattr(mcp_server, "_request", fake_request)
    return calls, responses


def test_sentinel_status_maps_readiness_fields(recorded):
    calls, responses = recorded
    responses["/sentinel/status"] = {
        "enabled": True, "protection_level": "guardian", "automation": "active",
        "threat_count": 2, "events_by_severity": {"MEDIUM": 2},
        "open_incidents": 0, "unread_notifications": 1, "last_scan": None,
        "retention_days": 30, "scan_running": False,
    }
    result = asyncio.run(mcp_server.fetch_sentinel_status())
    assert result["enabled"] is True
    assert result["protection_level"] == "guardian"
    assert result["threat_count"] == 2
    assert result["events_by_severity"] == {"MEDIUM": 2}
    assert calls[0]["path"] == "/sentinel/status"


def test_sentinel_findings_validates_and_filters(recorded):
    calls, responses = recorded
    responses["/sentinel/events"] = {"events": [{"severity": "HIGH"}], "count": 1}
    result = asyncio.run(
        mcp_server.fetch_sentinel_findings(limit=5, min_severity="high"))
    assert result["count"] == 1
    assert "limit=5" in calls[0]["path"]
    assert "min_severity=HIGH" in calls[0]["path"]

    with pytest.raises(ToolError):
        asyncio.run(mcp_server.fetch_sentinel_findings(limit=0))
    with pytest.raises(ToolError):
        asyncio.run(mcp_server.fetch_sentinel_findings(limit=999))
    with pytest.raises(ToolError):
        asyncio.run(
            mcp_server.fetch_sentinel_findings(min_severity="SEVERE"))
    assert len(calls) == 1


def test_sentinel_limit_rejects_non_integers(recorded):
    _calls, _responses = recorded
    with pytest.raises(ToolError):
        asyncio.run(mcp_server.fetch_sentinel_findings(limit="lots"))
    with pytest.raises(ToolError):
        asyncio.run(mcp_server.fetch_sentinel_incidents(limit="2.5"))
    with pytest.raises(ToolError):
        asyncio.run(mcp_server.fetch_sentinel_findings(limit=None))


def test_sentinel_report_rejects_bad_day(recorded):
    _calls, _responses = recorded
    with pytest.raises(ToolError):
        asyncio.run(mcp_server.fetch_sentinel_report(day="yesterday"))
    result = asyncio.run(mcp_server.fetch_sentinel_report(day="2026-11-19"))
    assert result == {}


def test_sentinel_scan_posts_and_compacts(recorded):
    calls, responses = recorded
    responses["/sentinel/scan"] = {
        "status": "ok", "baseline": False, "scanned_at": "2026-11-19T10:00:00+00:00",
        "findings": [{"rule_id": "process.temp_executable", "severity": "MEDIUM",
                      "title": "Executable launched from a temporary download location",
                      "verified": False}],
        "incidents": [], "sources": {"process": {"status": "ok"}, "network": {"status": "ok"}},
        "automation": "active", "suppressed": 0,
    }
    result = asyncio.run(mcp_server.run_sentinel_scan())
    assert calls[-1]["method"] == "POST"
    assert result["finding_count"] == 1
    assert result["findings"][0]["rule_id"] == "process.temp_executable"
    assert result["sources"]["process"]["status"] == "ok"


def test_sentinel_connections_is_read_only(recorded):
    calls, responses = recorded
    responses["/sentinel/connections"] = {"count": 1, "connections": [
        {"process": "chrome.exe", "remote_address": "93.184.216.34"}]}
    result = asyncio.run(mcp_server.fetch_sentinel_connections())
    assert result["count"] == 1
    assert calls[0]["method"] == "GET"


def test_sentinel_learning_is_read_only(recorded):
    calls, responses = recorded
    responses["/sentinel/learning"] = {
        "suggestions": [{"dedupe_key": "process.temp_executable:c:\\x.exe",
                         "dismissal_count": 3}],
        "threshold": 3,
    }
    result = asyncio.run(mcp_server.fetch_sentinel_learning())
    assert result["suggestions"][0]["dismissal_count"] == 3
    assert calls[0]["method"] == "GET"
    assert calls[0]["path"] == "/sentinel/learning"
