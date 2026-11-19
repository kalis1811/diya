# Diya MCP server

## Diya using Sequential Thinking

Diya can act as an MCP client for complex planning, debugging, design,
comparison, and longer analysis questions. It launches the official
`@modelcontextprotocol/server-sequential-thinking` package with `npx` only for
those questions. Node.js 24+ and npm/npx are required. The package is pinned to
version 2.0.0 and npm downloads it on the first qualifying question.

Intermediate tool reasoning stays inside the model/tool loop. Diya returns its
final answer to the chat. This helps organize reasoning; it does not train the
model or add factual knowledge. Disable the optional MCP assistance in `.env` with:

```dotenv
BRAIN_SEQUENTIAL_THINKING=false
```

Restart Diya after changing `.env`. Short everyday questions continue through
the existing chat path without starting an MCP process.

## Diya inspecting its own project

For complex questions about Diya's implementation, the same tool loop also
offers a local, read-only project MCP server. `project_search` finds source
locations and `project_read` returns numbered lines. Access is limited to
project code and docs under `brain`, `scripts`, `docs`, `tests`, and selected
Flutter source, plus a few root configuration files. It excludes `.env`,
personal data, runtime storage, dependencies, and build output. It cannot edit
or delete files. When this server is available, Diya is instructed to inspect
the source before claiming it cannot identify project files.

For self-scan and general improvement requests, `project_inventory` lists the
allowed files and extracts module summaries and symbols from the current source.
`project_chat_flow` returns verified file and line references for the chat request
path across the API, engine, and front ends. Diya should use these tools before
answering codebase questions and should cite only the returned evidence.

Diya provides a local stdio MCP server so MCP-compatible applications can ask
Diya questions and inspect its local knowledge base. The MCP server delegates
to Diya's HTTP API; it does not open the embedded Qdrant index itself.

For ChatGPT, Claude, or Cursor over a Cloudflare Tunnel, use the authenticated
Streamable HTTP transport described in [remote-mcp.md](remote-mcp.md). It exposes
the same read-only tools; the local stdio setup below needs no tunnel.

## Available tools

- `diya_ask`: asks Diya a local chat/RAG question and returns its answer,
  retrieved sources, and timing. It refuses requests that would create reminders,
  save memories, open a browser, or fetch current news.
- `diya_list_knowledge`: lists indexed document names and the chunk count.
- `diya_status`: reports API readiness, configured models, and indexed chunks.

When Sentinel is enabled, six read-only security tools are also exposed:
`sentinel_status`, `sentinel_findings`, `sentinel_incidents`,
`sentinel_connections`, `sentinel_report`, and `sentinel_scan`. They delegate to
the local Sentinel API. Approval and execution endpoints are intentionally not
available over MCP, so a client can inspect security state but never decide on
or apply a response action. See [the Sentinel guide](sentinel.md).

The MCP tools do not create conversations or change Diya's data. Start Diya first so its API is available on
`127.0.0.1:8400` (or the configured `BRAIN_API_PORT`).
The MCP server reads the existing admin username and password from Diya's local
`.env` file to authenticate to the API; credentials are not sent to the MCP host
or included in tool results.

## Install and run

From Command Prompt:

```cmd
cd /d C:\intern\rag
uv sync
uv run python -m brain.mcp_server
```

The server waits for an MCP client over stdin/stdout, so a blank terminal is
normal. Do not type chat messages into that process. Press **Ctrl+C** to stop
it when running manually.

## Connect an MCP client

For clients that use a `mcpServers` JSON configuration, add:

```json
{
  "mcpServers": {
    "diya": {
      "command": "uv",
      "args": [
        "--directory",
        "C:\\intern\\rag",
        "run",
        "python",
        "-m",
        "brain.mcp_server"
      ]
    }
  }
}
```

Restart the MCP client after saving its configuration. Keep the Diya API
running; the MCP child process connects to it on localhost. If the client
cannot find `uv`, use the full path returned by `where uv` as `command`.
