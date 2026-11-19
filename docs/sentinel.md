# Diya Sentinel

Sentinel is Diya's local Windows security monitor. It watches processes,
network connections, persistence locations, logon events, and optionally
protected files, then records findings and incidents in `data/sentinel/`.
Monitoring is **read-only by default**: nothing is blocked, killed, moved, or
changed unless you explicitly approve a proposed response action.

This guide covers what Sentinel watches, how detection and approval work, the
HTTP and MCP surfaces, the desktop dashboard, and how to run it in the
background.

## Safety model

- Findings are evidence, not proof. Every finding carries a severity
  (`INFO`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), a confidence score, and a
  verification state. An AI suspicion is never treated as confirmed malware.
- Deterministic code decides what happens. The local model can explain
  findings and answer questions through read-only tools; it cannot change the
  protection level, approve an action, or execute one.
- Response actions require owner approval in the app or over the authenticated
  API. Execution is a second explicit step; the API refuses to execute an
  action that was not approved.
- Emergency stop disables automated responses until you release it. Scans keep
  recording findings while automation is stopped. The stop is persisted in
  `protection.json`, so it survives a restart; release it from the dashboard
  when you are ready for actions to run again.
- Sentinel never disables Windows Defender, never weakens Windows Firewall, and
  never stores plaintext secrets. Approved firewall rules are additive blocks
  for a specific remote address only.
- Protected processes (PID 4 and below, core system processes) and protected
  directories (`C:\Windows`, `Program Files`, `Program Files (x86)`, and
  `C:\ProgramData`) are excluded from every action backend. Quarantine copies
  the file into `data/sentinel/quarantine/`, verifies the SHA-256 of the copy,
  and only then removes the original; if any step fails the original stays in
  place and the action fails loudly. Restore is confined to the quarantine
  folder, re-verifies the hash, and refuses to write into a protected
  directory. Evidence is copied, never destroyed.
- Features that need Windows administrator permissions degrade loudly. Logon
  event monitoring (4624/4625/1102) and firewall rule changes need Diya running
  elevated; without elevation the affected source reports `unavailable` in the
  scan result and one log entry explains it. Nothing is silently skipped.

## What it monitors

| Source | What is read | Notes |
| --- | --- | --- |
| Processes | Running processes, parent/child links, executable paths | Read-only snapshot |
| Network | Established TCP connections with owning process and PID | Only public remote addresses are surfaced |
| Persistence | Run keys, startup folders, services, scheduled tasks | Compared against a baseline |
| Logon | Security events 4624, 4625, 1102 | Needs elevation; read-only |
| Files | Hashes for configured protected paths | Optional; `BRAIN_SENTINEL_PROTECTED_PATHS` |

Detection rules include `process.temp_executable`, `process.office_child_shell`,
`network.script_host_public`, `logon.security_log_cleared`,
`logon.failed_burst`, `persistence.new_autorun`, `persistence.new_service`,
`persistence.new_scheduled_task`, `file.startup_change`, and
`file.protected_change`. HIGH findings can open an incident, and repeated
identical findings are deduplicated for a short window.

## Protection levels

| Level | Behavior |
| --- | --- |
| `guardian` (default) | Detect and notify only. No response actions are proposed. |
| `active_defense` | Propose conservative fixes for high-confidence findings; each waits for owner approval. |
| `incident_response` | Same proposals, with more aggressive evidence preservation. |

Only HIGH-or-above findings with sufficient confidence produce proposals:
terminate a child shell, quarantine a changed startup file, block a remote
address that failed logons and then succeeded, or preserve evidence. Low
severity or low confidence findings are reported but never act.

## Desktop dashboard

Open **Sentinel security** in the Diya sidebar (desktop jumps to the dashboard;
on a narrow window it opens as a full screen). The dashboard shows:

- monitoring state, automation state, protection level, finding and incident
  counts, and the last scan time;
- **Run scan**, **Pause/Resume monitoring**, **Daily report**, and
  **Emergency stop / Release stop**;
- notifications with per-item and mark-all-read controls;
- open incidents and recent findings with severity, confidence, and verified
  markers; each finding row has a status menu (**Dismiss**, **False positive**,
  **Mark investigating**, **Mark resolved**) and shows its current status badge;
- a **Learning** section: when the same finding is dismissed three times,
  Sentinel proposes an exact exception that you can allowlist after a
  confirmation dialog, snooze for 30 days, or later remove; nothing is
  suppressed until you approve it;
- response actions with **Approve**, **Deny**, **Execute**, and (for executed
  quarantine actions) **Restore** buttons; denied and executed history stays
  out of the list, and **Execute** is disabled while the emergency stop is
  engaged;
- an authorized-assessment form that requires ticking the authorization box
  before it runs; `semgrep` and `yara` also require a local rules path, and
  `zap` is shown but disabled because this build has no local ZAP runner.

The dashboard talks to the same authenticated API; there is no separate
permission path.

## HTTP API

All routes require Diya's Basic authentication and listen on loopback only.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/sentinel/status` | State, counts, last scan |
| POST | `/sentinel/enable` / `/sentinel/disable` | Owner pause/resume |
| POST | `/sentinel/emergency-stop` | Disable automated responses |
| POST | `/sentinel/emergency-stop/release` | Re-enable automated responses |
| POST | `/sentinel/scan` | Run one read-only scan (409 if busy) |
| GET | `/sentinel/events` | Findings (`limit`, `min_severity`) |
| POST | `/sentinel/events/{id}/status` | Owner sets `dismissed`, `false_positive`, `investigating`, or `resolved` |
| GET | `/sentinel/learning` | Dismissal-based suggestions, threshold, snooze days |
| POST | `/sentinel/learning/accept` | Allowlist the exact suggested key |
| POST | `/sentinel/learning/ignore` | Snooze a suggestion for 30 days |
| GET | `/sentinel/incidents` | Incidents |
| GET | `/sentinel/connections` | Established public connections |
| GET | `/sentinel/notifications` | Alerts (`unread_only`) |
| POST | `/sentinel/notifications/read` | Mark notifications read |
| GET | `/sentinel/report` | Deterministic daily report (`day=YYYY-MM-DD`) |
| GET/POST | `/sentinel/protection-level` | Read or set the protection level |
| GET | `/sentinel/actions` | Response actions (`status` filter) |
| POST | `/sentinel/actions/{id}/approve|deny|execute|restore` | Owner decisions |
| GET/POST | `/sentinel/assessments` | Authorized security assessments |
| GET/POST/DELETE | `/sentinel/allowlist` | Owner allowlist entries |

Invalid severities and dates return 422. An action in the wrong state (not
proposed, not approved, no longer executable) returns 409. An action whose
backend is unavailable (for example firewall rules not enabled or Diya not
elevated) returns 503, and a backend failure during execution returns 500;
both carry the reason, so nothing fails silently. `/sentinel/scan` is
throttled to 3 requests per minute per owner and answers 429 with a
`Retry-After` header beyond that; a scan already running returns 409.

## MCP tools

When the MCP server is connected, these read-only tools are available:
`sentinel_status`, `sentinel_findings`, `sentinel_incidents`,
`sentinel_connections`, `sentinel_learning`, `sentinel_report`, and
`sentinel_scan`. They delegate to the HTTP API. Approval, execution, status
changes, and learning accept/ignore are deliberately **not** exposed over MCP,
so an external client can inspect but never decide.

In normal chat, status and count questions ("Do I have any Sentinel findings?",
"Is Sentinel enabled?", "Am I safe on this machine?"), requests for the list
or latest details, unread notifications, and an explicit "run a scan" are
answered deterministically from stored state with no model call, so they
return in milliseconds; a requested scan runs exactly once and reports its
counts. Explanatory questions ("explain", "why", "what should I do",
"investigate") go to the same read-only tool set with a bounded loop. If the
local model cannot run tools, the deterministic brief still reports
monitoring state, severity counts, the last scan time, the latest findings,
and the caveat that findings are evidence, not proof.

## Authorized security testing

`POST /sentinel/assessments` (and the dashboard form) runs an installed tool
against a target you own or are authorized to test:

- `nmap` (`scan_host` targets, loopback by default), `semgrep` and `yara`
  (path targets; both need a local rules path passed as `config`), and `trivy`
  (filesystem path; it may download its vulnerability database on first run).
- `zap` is listed for discovery but not runnable in this build: it requires a
  running ZAP instance and returns an error telling you to use the ZAP API or
  `zap-cli` separately. Sentinel does not start or install it.
- The request must set `"authorized": true`; targets outside loopback must be
  on the allowlist. The API refuses arbitrary public hosts with a scope error.
- Sentinel never steals credentials, deploys malware, or runs destructive
  tests, and never hacks back.
- Tools must already be installed. A missing tool returns an error that names
  it; Sentinel does not silently install software.

## Learning from dismissals

Sentinel never learns on its own. Only an owner marking a finding **dismissed**
or **false positive** contributes a signal:

- three such dismissals of the same `dedupe_key` produce a suggestion listing
  the rule, subject, and count;
- **Allowlist exact match** adds a typed `finding` allowlist entry whose value
  is exactly that `dedupe_key`; future scans skip the matching finding and
  count it under `learned_suppressed` in the scan result;
- **Ignore 30 days** snoozes the suggestion; it can only resurface after the
  snooze ends *and* a new dismissal arrives;
- marking a finding **investigating** or **resolved** resets the dismissal
  streak, as does dismissing a different subject;
- removing the exception from the dashboard restores detection, and the
  suggestion returns;
- findings are matched exactly; no fuzzy or model-driven suppression exists.

## Running it in the background

Set the options in `.env` and restart Diya:

```dotenv
BRAIN_SENTINEL_ENABLED=on
BRAIN_SENTINEL_POLL_SECONDS=15
BRAIN_SENTINEL_RETENTION_DAYS=30
# BRAIN_SENTINEL_PROTECTED_PATHS=C:\Users\you\Documents;C:\Windows\System32\drivers\etc\hosts
# BRAIN_SENTINEL_FIREWALL_RULES=off
```

When enabled, the API scans once at startup and then every poll interval. If
you pause monitoring from the dashboard, the loop keeps its place without
scanning and resumes on the next tick after you re-enable it. Scan failures are
logged (`sentinel_scan_failed`) and the loop keeps running; an unavailable
source is logged once per process start. Shutdown cancels the loop and records
"Sentinel monitoring stopped."

Sentinel data lives in `data/sentinel/`:

- `events.jsonl` — findings (rotated and pruned by retention days)
- `incidents.json`, `actions.json`, `notifications.json`
- `assessments.json`, `allowlist.json`, `state.json`, `learning.json`
- `protection.json` — protection level and the persisted emergency-stop state
- `evidence/` — copied evidence preserved for incidents
- `quarantine/` — quarantined files plus the SHA-256 manifest

Back up or delete this folder to reset Sentinel history. Deleting it while
Diya runs is not supported.

## Start at logon (optional)

To keep Diya and Sentinel running after you sign in, register a per-user
scheduled task from Command Prompt in the project folder:

```cmd
scripts\install_diya_autostart.cmd
```

This creates a task named **Diya background** that runs
`scripts\diya_background.cmd` at your logon with normal user rights. The task
starts the API through `scripts\watchdog_api.py`, starts the remote MCP server
too when `BRAIN_MCP_PUBLIC_URL` is set, and writes logs to:

- `data\logs\diya-background.log` — API and watchdog output
- `data\logs\diya-mcp.log` — MCP output, when enabled

It does **not** request administrator rights. Logon-event monitoring needs an
elevated process, so those events stay `unavailable` in a normal-rights
background start; run Diya elevated yourself if you need them. The installer
also warns when `BRAIN_SENTINEL_ENABLED` is not `on`, because the task will then
start Diya without scans.

```cmd
schtasks /Run /TN "Diya background"
schtasks /Query /TN "Diya background" /V /FO LIST
scripts\uninstall_diya_autostart.cmd
```

Removing the task does not stop a Diya API that is already running. Sentinel
still follows the dashboard pause/resume and poll settings while the task runs.

## Tests

```cmd
uv run pytest tests/test_sentinel_api.py tests/test_sentinel_engine.py tests/test_sentinel_tools.py tests/test_sentinel_learning.py tests/test_sentinel_limits.py tests/test_sentinel_lifecycle.py tests/test_mcp_sentinel.py
```

Flutter dashboard coverage lives in `test/sentinel_page_test.dart` and
`test/api_client_test.dart`. All tests use fake monitors and never test malware
on the real machine; disruptive actions are mocked.
