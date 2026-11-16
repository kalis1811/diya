# Agent Evaluation

## Automated checks

`tests/test_agent_planner.py` covers validated plans, prompt-injection framing, unknown tools, invalid arguments, and dependency cycles. `tests/test_agent_execution.py` covers output matching, completion, dependent and parallel work, exact-owner approval, digest rejection, autonomy denial, retry, timeout, invalid output, cancellation, and safe replanning. `tests/test_agent_controller.py` covers planning, active-run exclusion, cancellation, and planning timeout. `tests/test_agent_rate_limit.py` covers per-owner operation limits. `tests/test_tool_registry.py` and `tests/test_api.py` cover schemas, tool exposure, task ownership, and approval routes.

## Evaluation dimensions

| Dimension | Evidence collected |
| --- | --- |
| Plan validity | Schema/graph validation and rejected-plan tests. |
| Permission correctness | Level 0–3 checks, exact action approval, owner and digest mismatch tests. |
| Execution reliability | Step state, attempts, duration, failure type, and cancellation state in ledger. |
| Result quality | Deterministic verifier state and evidence digest for each completed step. |
| Performance | `planning_ms` and per-step `duration_ms`; compare p50/p95 over repeated local runs with identical mocked tools and a fixed test set. |
| Recovery | Re-run idempotent failed work; do not replay uncertain non-idempotent work. |

No model-quality, latency, or GPU-memory benchmark is claimed by the implementation report unless run on the target machine with a fixed model, prompt set, and warmed runtime. The current tests use deterministic mock handlers and do not measure NVIDIA GPU memory or real external-service reliability.

## Release checks

Run the project Python test suite, JS tests, and Flutter analyzer. Run a separate local integration pass with Ollama and Qdrant online, then exercise approval, cancellation, restart recovery, and the configured Gmail/Calendar/NewsAPI integrations. Keep credentials and test data local.
