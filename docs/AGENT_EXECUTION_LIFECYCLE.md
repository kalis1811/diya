# Agent Execution Lifecycle

`PLANNING → PENDING → EXECUTING → VERIFYING → COMPLETED`

Other persisted outcomes are `WAITING_FOR_APPROVAL`, `PARTIALLY_COMPLETED`, `FAILED`, and `CANCELLED`. A task can resume from waiting, partial, or failed state. Replanning is allowed only when prior operations were read-only and idempotent; replacement plans cannot repeat a previously verified tool call with identical arguments. Completed tasks are terminal.

1. The controller creates a task owned by the authenticated user and records planning start.
2. The planner returns a bounded structured graph. The backend validates tool registration, arguments, step IDs, dependency references, acyclicity, and supported verifier criteria.
3. The controller saves the plan and planning duration to the ledger.
4. Before a step runs, the permission manager allows it, denies it, or leaves it waiting for exact action approval.
5. The engine persists `executing` before dispatch. Only independent steps explicitly marked parallel-safe, idempotent, and read-only share a concurrent wave. Dependents wait for verified prerequisites.
6. The registry enforces per-tool arguments, permission, output schema, and timeout. Retry is bounded and only for idempotent read-only calls that return a retryable error.
7. The verifier checks the actual output against the expected-output description using allow-listed deterministic criteria. The ledger stores state, evidence labels, duration, attempt count, error type, and a SHA-256 output digest, not the raw output.
8. The task becomes complete only when every planned step is verified. Otherwise it stays partial, failed, waiting, or cancelled.

Cancellation takes effect between tool calls. A synchronous integration already executing in a worker thread cannot be forcibly stopped safely; its timeout and external client's own timeout bound the wait, and uncertain non-idempotent work is not repeated after restart.

The task API is the only path for agent-managed completion. Manual state-transition and step-record routes cannot set agent execution or verification states.
