# Security Policy

## Supported Versions

Security fixes are provided for the latest code on the `main` branch. Older
commits and releases may not receive security updates.

## Reporting a Vulnerability

Please report suspected vulnerabilities privately through the repository’s
**Security** tab using **Report a vulnerability** (GitHub Private Vulnerability
Reporting), if that option is available. Do not report vulnerabilities in a
public issue.

Include:

- Affected version or commit
- Steps to reproduce and the expected security impact
- Any safe proof of concept that does not access other people’s data

Please do not include passwords, API keys, personal documents, chat exports, or
other private data in a report.

The maintainers will review reports and follow up through GitHub. Please allow
time for investigation and a fix before publicly disclosing the issue.

## Running Diya on a private network

Diya uses HTTP Basic authentication and the API now refuses to bind directly to
non-loopback addresses over HTTP. Keep port 8400 local. For a phone or remote
client, put an HTTPS reverse proxy such as Tailscale Serve in front of
`http://127.0.0.1:8400`; do not forward port 8400 from the router or expose it
directly to a LAN or the public internet. HTTPS protects credentials and chat
data between the client and the proxy.

The API adds browser security headers, including a Content Security Policy,
frame restrictions, MIME sniffing protection, a restrictive referrer policy,
and microphone-only media permission for the same origin. These headers do not
replace HTTPS when traffic leaves the local computer.

## Diya Sentinel (read-only monitoring)

Sentinel is off by default (`BRAIN_SENTINEL_ENABLED=off`). When enabled it only
reads: process list, network connections, registry Run keys, Startup folders,
services, scheduled tasks, security events, and optionally SHA-256 hashes of
paths you list in `BRAIN_SENTINEL_PROTECTED_PATHS`. It never stops processes,
blocks connections, edits persistence, or changes Windows Defender/firewall
settings, and it does not call the network. Findings are stored locally in
`data/sentinel/` (JSONL, rotated at 5 MB, pruned after
`BRAIN_SENTINEL_RETENTION_DAYS`).

Running Diya without administrator rights is supported. Logon-event monitoring
needs admin to read the Security log, and a few protected services cannot be
enumerated without it; the status endpoint reports both as unavailable or
partially covered with a reason instead of failing silently.

### Protection levels and owner approval

`guardian` (default) detects, records one notification per HIGH+ incident, and
only recommends. `active_defense` additionally proposes response actions, and
`incident_response` also writes a non-destructive evidence bundle per incident.
Nothing disruptive happens automatically: every action stays `proposed` until
the owner approves it through `/sentinel/actions/{id}/approve`, and
`/sentinel/emergency-stop` blocks all execution until released. Protected
processes (PID 4 and below, core Windows processes), protected roots
(`C:\Windows`, `Program Files`), and allowlisted paths are refused. Quarantine
moves the file into `data/sentinel/quarantine/` with a SHA-256 manifest;
restore verifies that hash before moving it back, and evidence preservation
copies files instead of deleting anything.

Firewall blocking is disabled unless `BRAIN_SENTINEL_FIREWALL_RULES=on`, and it
then uses `netsh` rules that need an elevated shell; without elevation the
action reports unavailable instead of pretending to succeed.

### Authorized security testing

`POST /sentinel/assessments` requires `"authorized": true` from the owner.
Targets default to loopback; any other host must be present in the `scan_host`
allowlist, and URLs or `host:port` targets are rejected. Only the tools nmap,
semgrep, trivy, yara, and zap are supported, each run with a timeout and stored
as a result record. Missing binaries are reported, never installed. ZAP needs a
separately running instance. Credential theft, malware deployment, destructive
tests, and scanning arbitrary public targets are not implemented.

### Assistant access

Chat can answer questions such as "is my laptop safe?", "check my network
connections", and "show today's report" through registered read-only Sentinel
tools (`sentinel.status`, `sentinel.findings`, `sentinel.incidents`,
`sentinel.connections`, `sentinel.report`, `sentinel.actions`,
`sentinel.scan`). The model can read and explain; it cannot change protection
levels, approve or execute actions, or quarantine anything. If the model cannot
call tools, a deterministic brief built from stored telemetry answers instead.

