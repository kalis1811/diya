# Agent Permission Model

The authenticated API user is the task owner. Task endpoints check ownership; an approval cannot be transferred to another owner. Tool permission is derived from the registered tool definition, never from a model-produced `consequential` flag.

| Autonomy | Behavior |
| --- | --- |
| 0 — Observe | May inspect and propose; no execution. |
| 1 — Recommend | May propose; no execution. |
| 2 — Routine | Execution requires explicit approval for each action. |
| 3 — Supervised | Only configured, registered, read-only low-risk tools may run without per-action approval. Other actions require approval. |

The configured ceiling in `BRAIN_AUTONOMY_LEVEL` is combined with the task's autonomy using the lower level. Configured unattended tools are listed in `BRAIN_AGENT_LOW_RISK_TOOLS`; the tool must also be registered as read-only. The default list excludes browser opening and all writes.

An approval request shows the action, tool, arguments, permission, and expected result. Its SHA-256 digest binds the task ID, owner, objective, scope, step ID, arguments, dependencies, and criteria. The backend recomputes and compares the digest before recording approval. Editing any bound value invalidates the receipt. Approval is recorded before execution and does not imply success.

No tool provides unrestricted shell access. Gmail's existing integration is read/search and draft only; there is no email-send capability. External writes require an explicit approval if such a tool is added later.

The API applies per-process sliding-window limits per authenticated owner: six plan requests, twelve execute requests, three replan requests, and twenty approvals per minute. These limits are independent by operation and return HTTP 429 with `Retry-After`. They are intended as local abuse protection; deployments with multiple workers need a shared limiter.
