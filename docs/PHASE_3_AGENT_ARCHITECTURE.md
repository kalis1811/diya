# DIYA Phase 3 Agent Architecture

## Runtime path

```mermaid
flowchart LR
  UI[Browser and Flutter] --> API[Authenticated FastAPI task API]
  API --> C[AgentController]
  C --> P[AgentPlanner]
  P --> LLM[Provider neutral LLM interface]
  P --> G[Validated dependency graph]
  G --> PM[PermissionManager]
  PM --> X[AgentExecutionEngine]
  X --> R[Typed ToolRegistry]
  R --> I[Existing app integrations]
  X --> V[ResultVerifier]
  C --> CL[CaretakerLedger]
  X --> CL
  V --> CL
  CL --> UI
```

## Boundaries

- The planner proposes tasks only. It cannot grant permissions or claim execution.
- The controller routes agent requests through the existing Phase 2 `ReasoningPipeline` for intent and memory/RAG/tool need classification; audit logs contain coarse metadata, not hidden reasoning.
- The backend validates tool names and argument schemas against registered definitions.
- Permission decisions are made by `PermissionManager` using task owner, autonomy ceiling, registered permission, and an action-bound approval digest.
- The execution engine follows a validated DAG, runs independent safe read-only/idempotent steps concurrently, records checkpoints, applies timeouts, and verifies outputs.
- Recovery replanning is restricted to prior read-only, idempotent operations and rejects exact repeats of verified calls.
- `CaretakerLedger` is the durable source for task state, per-step state, verification digests, and bounded metadata logs.
- The tool registry exposes existing browser, Gmail, Calendar, NewsAPI, research, memory, knowledge, and project-inspection integrations. It has no shell or arbitrary URL-fetch tool.
- Browser and Flutter use the same API and permission decisions. Progress shown is persisted backend state.

## Execution safety

Only deterministic verifier criteria are accepted: `schema_valid`, `non_empty`, `has_sources`, `has_citations`, `dependencies_verified`, and `expected_output_match`. The last criterion compares meaningful expected-output terms with the serialized tool result. Unsupported free-text checks cannot cause a task to be marked complete. A completed task requires every planned step to have a verified state and an output digest. Partial or failed results remain explicit.

Read-only idempotent operations may be retried only when the tool reports a transient/retryable error and declares a retry budget. Non-idempotent work is not automatically retried. Cancellation is checked between operations; synchronous calls already running in worker threads may finish before cancellation is observed.

## Existing infrastructure

The design keeps the current Ollama/Nemotron, FastAPI, LlamaIndex/Qdrant, local memory, Vosk/Faster-Whisper, and Piper stack. Phase 3 uses the provider and integration abstractions already added in Phase 2; it does not replace their implementations.
