"""Expose Diya's local API to MCP-compatible clients.

The default transport is stdio for local MCP hosts. ``--http`` starts the
loopback-only Streamable HTTP endpoint used by the Cloudflare tunnel; it requires
``BRAIN_MCP_PUBLIC_URL`` so OAuth metadata advertises the public issuer.

Both transports call the existing HTTP API instead of opening Qdrant itself.
Diya uses Qdrant's embedded local mode, which must not be opened by a second
process while the API is running.
"""
from __future__ import annotations

import logging
import sys
from datetime import date
from typing import Any
from urllib.parse import urlencode

import httpx
from mcp.server import MCPServer
from mcp.server.auth.provider import OAuthAuthorizationServerProvider
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError

from brain.browser_actions import parse_browser_command
from brain.config import get_settings
from brain.memory import parse_remember_command
from brain.news import is_news_request
from brain.reminders import parse_reminder

settings = get_settings()
API_BASE_URL = f"http://127.0.0.1:{settings.api_port}"
API_TIMEOUT = httpx.Timeout(120.0, connect=3.0)


async def _request(path: str, *, method: str = "GET",
                   payload: dict[str, Any] | None = None) -> dict[str, Any]:
    if len(settings.admin_password) < 10:
        raise ToolError(
            "Diya's local admin login is not configured. Set BRAIN_ADMIN_PASSWORD "
            "in the project's .env file, then restart Diya.")
    try:
        async with httpx.AsyncClient(timeout=API_TIMEOUT) as client:
            response = await client.request(
                method, f"{API_BASE_URL}{path}", json=payload,
                auth=(settings.admin_username, settings.admin_password))
            response.raise_for_status()
            result = response.json()
    except httpx.ConnectError as exc:
        raise ToolError(
            f"Diya API is not responding at {API_BASE_URL}. Start Diya with "
            "run_diya.bat, then call this tool again.") from exc
    except httpx.TimeoutException as exc:
        raise ToolError(
            "Diya API timed out. Check that the API and Ollama are running, then retry.") from exc
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.json().get("detail", exc.response.reason_phrase)
        except (ValueError, AttributeError):
            detail = exc.response.reason_phrase
        raise ToolError(f"Diya API returned HTTP {exc.response.status_code}: {detail}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise ToolError(f"Could not read a valid response from Diya API: {exc}") from exc

    if not isinstance(result, dict):
        raise ToolError("Diya API returned an unexpected response format.")
    return result


_SENTINEL_SEVERITIES = {"INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"}


async def fetch_sentinel_status() -> dict[str, Any]:
    """Read Sentinel's protection level, counts, and last scan."""
    return await _request("/sentinel/status")


def _bounded_limit(value: Any, low: int, high: int) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ToolError(
            f"limit must be an integer between {low} and {high}.") from exc
    if not low <= number <= high:
        raise ToolError(f"limit must be between {low} and {high}.")
    return number


async def fetch_sentinel_findings(limit: int = 20,
                                  min_severity: str | None = None) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": _bounded_limit(limit, 1, 200)}
    if min_severity:
        severity = min_severity.strip().upper()
        if severity not in _SENTINEL_SEVERITIES:
            raise ToolError(
                "min_severity must be INFO, LOW, MEDIUM, HIGH, or CRITICAL.")
        params["min_severity"] = severity
    return await _request(f"/sentinel/events?{urlencode(params)}")


async def fetch_sentinel_incidents(limit: int = 10) -> dict[str, Any]:
    return await _request(
        f"/sentinel/incidents?limit={_bounded_limit(limit, 1, 50)}")


async def fetch_sentinel_connections() -> dict[str, Any]:
    return await _request("/sentinel/connections")


async def fetch_sentinel_learning() -> dict[str, Any]:
    """Read suggestions learned from dismissed findings; never accepts them."""
    return await _request("/sentinel/learning")


async def fetch_sentinel_report(day: str | None = None) -> dict[str, Any]:
    path = "/sentinel/report"
    if day:
        try:
            date.fromisoformat(day)
        except ValueError as exc:
            raise ToolError("day must be an ISO date (YYYY-MM-DD).") from exc
        path += f"?day={day}"
    return await _request(path)


async def run_sentinel_scan() -> dict[str, Any]:
    result = await _request("/sentinel/scan", method="POST")
    findings = result.get("findings") or []
    incidents = result.get("incidents") or []
    return {
        "status": result.get("status"),
        "scanned_at": result.get("scanned_at"),
        "baseline": result.get("baseline"),
        "automation": result.get("automation"),
        "suppressed": result.get("suppressed", 0),
        "finding_count": len(findings),
        "findings": findings[:20],
        "incident_count": len(incidents),
        "incidents": incidents[:10],
        "sources": result.get("sources", {}),
    }


def build_server(
    *,
    auth: AuthSettings | None = None,
    auth_server_provider: OAuthAuthorizationServerProvider[Any, Any, Any] | None = None,
) -> MCPServer:
    server = MCPServer(
        "diya",
        title="Diya Personal AI",
        description="Local MCP access to Diya's chat and personal knowledge base.",
        instructions=(
            "Use diya_ask for questions; it returns Diya's answer and any retrieved sources. "
            "Use diya_list_knowledge to inspect indexed files and diya_status to check readiness. "
            "Use the sentinel_* tools to read Diya Sentinel security status, findings, incidents, "
            "network connections, learning suggestions, and reports; they are read-only and cannot "
            "approve or execute response actions or accept learning suggestions. Diya's API and "
            "data are local to the owner's computer."
        ),
        version="0.1.0",
        auth=auth,
        auth_server_provider=auth_server_provider,
    )

    @server.tool()
    async def diya_status() -> dict[str, Any]:
        """Check Diya API readiness, chat model, embedding model, and indexed chunk count."""
        status = await _request("/health")
        return {
            "status": status.get("status"),
            "chat_model": status.get("model"),
            "embedding_model": status.get("embed_model"),
            "indexed_chunks": status.get("indexed_chunks", 0),
        }

    @server.tool()
    async def diya_list_knowledge() -> dict[str, Any]:
        """List document names in Diya's local knowledge base and its indexed chunk count."""
        data = await _request("/knowledge")
        files = data.get("files", [])
        return {
            "documents": [item.get("name") for item in files if item.get("name")],
            "document_count": len(files),
            "indexed_chunks": data.get("indexed_chunks", 0),
        }

    @server.tool()
    async def diya_ask(question: str, top_k: int = 5) -> dict[str, Any]:
        """Ask Diya a local chat/RAG question; return answer, sources, and timing.

        Requests that would save a memory, create a reminder, open a browser, or fetch
        current news are refused so an MCP call cannot silently cause those actions.
        """
        clean_question = question.strip()
        if not clean_question:
            raise ToolError("Question cannot be blank.")
        if len(clean_question) > 8000:
            raise ToolError("Question is too long; limit it to 8,000 characters.")
        if not 1 <= top_k <= 20:
            raise ToolError("top_k must be between 1 and 20.")
        if parse_remember_command(clean_question):
            raise ToolError("Saving memories is not enabled through MCP. Use Diya's memory controls directly.")
        if parse_reminder(clean_question):
            raise ToolError("Creating reminders is not enabled through MCP. Use Diya's Reminders panel directly.")
        if parse_browser_command(clean_question):
            raise ToolError("Opening websites is not enabled through MCP. Use Diya's chat directly for that action.")
        if is_news_request(clean_question):
            raise ToolError("Live news requests are not enabled through MCP; this server only handles local chat and knowledge.")

        result = await _request(
            "/query", method="POST",
            payload={"question": clean_question, "top_k": top_k,
                     "savage": False, "hacking": False,
                     "mcp_read_only": True},
        )
        return {
            "answer": result.get("answer", ""),
            "sources": result.get("sources", []),
            "timing": result.get("timing", {}),
        }

    @server.tool()
    async def sentinel_status() -> dict[str, Any]:
        """Check Diya Sentinel's protection level, finding counts, and last scan (read-only)."""
        return await fetch_sentinel_status()

    @server.tool()
    async def sentinel_findings(limit: int = 20,
                                min_severity: str | None = None) -> dict[str, Any]:
        """List stored Sentinel findings, optionally filtered by minimum severity (read-only)."""
        return await fetch_sentinel_findings(limit, min_severity)

    @server.tool()
    async def sentinel_incidents(limit: int = 10) -> dict[str, Any]:
        """List Sentinel security incidents with severity and status (read-only)."""
        return await fetch_sentinel_incidents(limit)

    @server.tool()
    async def sentinel_connections() -> dict[str, Any]:
        """List live established connections to public addresses with owning processes (read-only)."""
        return await fetch_sentinel_connections()

    @server.tool()
    async def sentinel_learning() -> dict[str, Any]:
        """List learning suggestions from dismissed findings; accepting stays owner-only (read-only)."""
        return await fetch_sentinel_learning()

    @server.tool()
    async def sentinel_report(day: str | None = None) -> dict[str, Any]:
        """Build Sentinel's deterministic daily security report (counts and markdown)."""
        return await fetch_sentinel_report(day)

    @server.tool()
    async def sentinel_scan() -> dict[str, Any]:
        """Run one read-only Sentinel detection scan and return new findings and incidents."""
        return await run_sentinel_scan()

    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    if "--http" in sys.argv[1:]:
        if len(sys.argv) > 2:
            raise SystemExit("Usage: python -m brain.mcp_server [--http]")
        from brain.mcp_http import run_http

        run_http()
        return
    # stdio is the right transport for a local MCP host that launches this process.
    build_server().run()


if __name__ == "__main__":
    main()
