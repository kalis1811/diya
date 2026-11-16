"""Expose Diya's local API to MCP-compatible clients over stdio.

The MCP process deliberately calls the existing HTTP API instead of opening
Qdrant itself. Diya uses Qdrant's embedded local mode, which must not be opened
by a second process while the API is running.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from brain.browser_actions import parse_browser_command
from brain.config import get_settings
from brain.memory import parse_remember_command
from brain.news import is_news_request
from brain.reminders import parse_reminder

settings = get_settings()
API_BASE_URL = f"http://127.0.0.1:{settings.api_port}"
API_TIMEOUT = httpx.Timeout(120.0, connect=3.0)

mcp = MCPServer(
    "diya",
    title="Diya Personal AI",
    description="Local MCP access to Diya's chat and personal knowledge base.",
    instructions=(
        "Use diya_ask for questions; it returns Diya's answer and any retrieved sources. "
        "Use diya_list_knowledge to inspect indexed files and diya_status to check readiness. "
        "Diya's API and data are local to the owner's computer."
    ),
    version="0.1.0",
)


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


@mcp.tool()
async def diya_status() -> dict[str, Any]:
    """Check Diya API readiness, chat model, embedding model, and indexed chunk count."""
    status = await _request("/health")
    return {
        "status": status.get("status"),
        "chat_model": status.get("model"),
        "embedding_model": status.get("embed_model"),
        "indexed_chunks": status.get("indexed_chunks", 0),
    }


@mcp.tool()
async def diya_list_knowledge() -> dict[str, Any]:
    """List document names in Diya's local knowledge base and its indexed chunk count."""
    data = await _request("/knowledge")
    files = data.get("files", [])
    return {
        "documents": [item.get("name") for item in files if item.get("name")],
        "document_count": len(files),
        "indexed_chunks": data.get("indexed_chunks", 0),
    }


@mcp.tool()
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
        payload={"question": clean_question, "top_k": top_k},
    )
    return {
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "timing": result.get("timing", {}),
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    # stdio is the right transport for a local MCP host that launches this process.
    mcp.run()


if __name__ == "__main__":
    main()
