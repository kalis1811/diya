# Remote MCP for ChatGPT, Claude, and Cursor

Diya's remote endpoint exposes the same three read-only tools as the local stdio
server over authenticated Streamable HTTP. A Cloudflare Tunnel publishes it
without opening a router port.

## Current prerequisites

- **ChatGPT:** custom MCP connectors require Plus, Pro, Business, Enterprise, or
  Edu. Free accounts cannot add one. Claude, Cursor, and Gemini CLI can connect
  with the same endpoint on their free tiers.
- **Cloudflare named tunnel:** requires a domain added to a Cloudflare account.
  Cloudflare's quick tunnels (`*.trycloudflare.com`) need no domain but produce a
  new random URL on every run and cannot use Cloudflare Access. Use them only for
  a one-off test.
- **Cloudflare Access:** optional for the MCP hostname (machine clients cannot
  complete a browser login), required for the web app hostname if you publish it.

## What runs

| Endpoint | Port | Exposure |
| --- | --- | --- |
| Diya API and web app | `127.0.0.1:8400` | Only `diya.<domain>`, behind Access |
| MCP + OAuth | `127.0.0.1:8401` | Only `mcp.<domain>`, protected by OAuth |

The MCP process has no `/query`, `/knowledge`, `/ingest`, `/docs`, or admin
routes. It calls the API over loopback using the admin credentials from `.env`;
those credentials never leave the machine.

## 1. Enable the MCP process

Add to `.env`:

```dotenv
BRAIN_MCP_PUBLIC_URL=https://mcp.example.com
```

Then either run `run_diya.bat` (it starts the MCP window when the URL is set) or
start it directly:

```cmd
cd /d C:\intern\rag
uv run python -m brain.mcp_server --http
```

The process refuses to start unless the public URL is HTTPS (HTTP is allowed only
for localhost), the admin password is at least 10 characters, and the bind host is
loopback.

OAuth clients and hashed tokens are stored in `data/secrets/mcp_oauth.json`. The
file contains no usable raw tokens. To disconnect every MCP client, stop the MCP
server, delete that file, and start it again; deleting it while the server runs
has no effect until the next restart.

## 2. Create the tunnel

Install `cloudflared`:

```powershell
winget install --id Cloudflare.cloudflared -e
```

Sign in and create a named tunnel:

```powershell
cloudflared tunnel login
cloudflared tunnel create diya
cloudflared tunnel list
```

`tunnel create` prints a tunnel UUID and writes
`%USERPROFILE%\.cloudflared\<UUID>.json`. Route both hostnames:

```powershell
cloudflared tunnel route dns diya diya.example.com
cloudflared tunnel route dns diya mcp.example.com
```

Create or edit `%USERPROFILE%\.cloudflared\config.yml`:

```yaml
tunnel: <TUNNEL-UUID>
credentials-file: C:\Users\<you>\.cloudflared\<TUNNEL-UUID>.json
ingress:
  - hostname: mcp.example.com
    service: http://127.0.0.1:8401
  - hostname: diya.example.com
    service: http://127.0.0.1:8400
  - service: http_status:404
```

Run it in a terminal:

```powershell
cloudflared tunnel run diya
```

For a one-off test without a domain, point a quick tunnel at the MCP port instead:

```powershell
cloudflared tunnel --url http://127.0.0.1:8401
```

Cloudflare prints a random `https://….trycloudflare.com` URL. Put that origin in
`BRAIN_MCP_PUBLIC_URL`, restart the MCP server, and use it in the client. The URL
changes on every run, so this is not suitable for a saved connector.

To keep it running across reboots, either add `cloudflared tunnel run diya` to
Task Scheduler to start at sign-in, or install the Windows service from an
elevated shell:

```powershell
cloudflared service install
```

The service runs as LocalSystem and looks for its config in the system profile.
If it starts without the tunnel, copy `config.yml` and the tunnel credentials
JSON to `C:\Windows\System32\config\systemprofile\.cloudflared\`, then run
`Restart-Service cloudflared`.

## 3. Protect the web hostname

In Cloudflare Zero Trust → Access → Applications:

1. Add a **self-hosted** application for `diya.example.com`.
2. Add an Allow policy for your email address (or your identity provider).
3. Do **not** put Access in front of `mcp.example.com`: ChatGPT and other MCP
   clients authenticate with OAuth, not a browser session. The MCP endpoint also
   rejects requests for any other `Host` header.

Optional hardening: add a second Access application for
`mcp.example.com/oauth/consent` (path match). Only that browser-facing password
form is gated; `/mcp`, `/authorize`, `/token`, `/register`, and the metadata
routes must stay reachable by the client.

Optionally publish only the MCP hostname and leave `diya.example.com` unrouted.

## 4. Add WAF and rate-limit rules

Cloudflare dashboard → Security → WAF:

- Skip bot challenges for the MCP transport if connector setup fails with a
  challenge page. Scope the rule to `http.host eq "mcp.example.com" and
  http.request.uri.path eq "/mcp"`.
- Rate-limit `POST /register` and `POST /oauth/consent` (for example, 10 requests
  per minute per IP). The app also enforces its own limits: 10 registrations per
  minute, 5 failed passwords per IP per 15 minutes, and 50 failures globally per
  15 minutes.
- Do not add an ingress rule that points at `127.0.0.1:8400` without Access.

## 5. Connect a client

### ChatGPT

Only on a paid plan.

1. Settings → Connectors → Advanced → enable **Developer Mode**.
2. Connectors → **Create**.
3. URL: `https://mcp.example.com/mcp`
4. Authentication: **OAuth**.
5. Connect, then approve the request with Diya's owner password.
6. In a chat, open **+** → Developer Mode and select the connector.

Diya advertises dynamic client registration, PKCE (S256), refresh tokens, and
revocation, so no client ID or secret needs to be pasted.

### Claude

Settings → Connectors → Add custom connector → paste
`https://mcp.example.com/mcp` → complete the OAuth prompt → approve with the
owner password.

### Other clients

Use a client that supports remote Streamable HTTP with OAuth. If it only accepts
local stdio servers, bridge it with a remote-MCP proxy that performs OAuth; the
access token is issued to that proxy and is not displayed to you for copying.

## Verify without a client

```bash
curl -s https://mcp.example.com/.well-known/oauth-protected-resource
curl -i -X POST https://mcp.example.com/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

The second call must return `401` with a `WWW-Authenticate` header that points at
the protected-resource metadata. A `200` means authentication is not being
enforced; stop and fix it before sharing the URL.

## Troubleshooting

- **`Invalid Host header` (421):** `BRAIN_MCP_PUBLIC_URL` does not match the
  hostname cloudflared forwards. Update it and restart the MCP process.
- **Connector creation fails with a Cloudflare challenge:** add the WAF skip rule
  above, or temporarily disable bot protection for the zone.
- **`invalid_target` on the consent screen:** the client requested a resource
  other than `BRAIN_MCP_PUBLIC_URL` or `<public URL>/mcp`. Use the exact public
  URL in the client configuration.
- **`Diya API is not responding`:** the MCP process is up but the API on port 8400
  is not. Start Diya fully before calling a tool.
- **`Port 8401 is in use`:** another MCP process is already running. Check the
  `Diya MCP` window or stop the other process.
- **OAuth loops in ChatGPT:** remove the connector in ChatGPT, confirm the public
  URL has no path, re-add it, and complete the consent page in the same browser.

## Local fallback

The stdio server still works without a tunnel:

```json
{
  "mcpServers": {
    "diya": {
      "command": "uv",
      "args": ["--directory", "C:\\intern\\rag", "run", "python", "-m", "brain.mcp_server"]
    }
  }
}
```

See [mcp-server.md](mcp-server.md) for the local tools and safety rules.
