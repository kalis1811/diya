# DIYA AI Phase 2 Implementation Report

**Implementation date:** 2026-11-15  
**Baseline:** `docs/ARCHITECTURE_AUDIT.md` (audit dated 2026-11-15)

## Summary

This phase adds a provider contract around the existing Ollama/Nemotron stack,
corrects embedding-provider readiness checks, establishes a permission-aware
tool registry and task planner, adds bounded task execution, and introduces
controlled NewsAPI or optional Brave web research and opt-in semantic memory
search. Existing FastAPI, LlamaIndex, Qdrant, BM25, memory stores, speech
engines, and frontends remain.

The Phase 2 implementation work is complete for the requested local-first
architecture. The operational limits below remain explicit: Ollama is the only
LLM adapter, external search requires user configuration, and no consequential
write tool is registered.

## Implemented

### Configuration and readiness

- `brain/model_readiness.py` selects the configured Ollama or SIE embedding
  endpoint and checks the configured model ID against provider inventory.
- `tests/test_live.py` and `scripts/check_models.py` use the same readiness
  logic. Live tests use a temporary known corpus rather than personal indexed
  documents.
- Added tests for both embedding providers and readiness failures.

### LLM boundary

- `brain/llm.py` defines chat, streaming, tool-call, structured-output,
  capability, and provider-neutral error contracts.
- `brain/ollama_client.py` implements the contract, detects capabilities using
  Ollama model metadata, passes tools/JSON schemas, handles request timeouts,
  and retries bounded transient failures. Streaming retries happen only before
  content has been yielded.
- `BRAIN_LLM_PROVIDER=ollama` is the validated default. No second provider is
  configured or claimed as supported.
- Health/about can report detected streaming, tool, structured-output, and
  thinking capability values; unknown metadata stays unknown.

### Tools and task execution

- `brain/tool_registry.py` stores tool name, description, input/output schemas,
  permission level, execution handler, and timeout. API clients can inspect
  registered metadata at `/tools`.
- Existing browser allowlist, Gmail search, Calendar read, NewsAPI, and
  allow-listed read-only project MCP tools are registered; no shell execution
  tool exists.
- `brain/agent_executor.py` executes only registry entries whose step IDs match
  the stored plan. It checks task and application autonomy, approval, status,
  cancellation, tool output, and evidence before completion.
- `brain/agent_planner.py` asks the configured model for a schema-constrained
  plan using only registered tools. Unknown tools and invalid arguments are
  rejected before task creation. `POST /tasks/plan` persists the typed plan;
  the execution endpoint accepts approval only and cannot replace planned
  tool arguments.
- Ledger events record plan creation, authorization, steps, and status changes.
  Completion requires each planned step and non-empty tool output evidence.

### Reasoning, research, and memory

- `brain/reasoning.py` provides the callback-based request pipeline with
  intent, memory/RAG/tool need flags, missing information, confidence, plans,
  evidence, contradiction checks, and safe failure handling. BrainEngine's
  normal and streaming queries pass through it. API responses include concise
  routing/verification metadata; hidden chain-of-thought is never returned.
- `brain/research.py` wraps existing NewsAPI search and optional Brave Search,
  retrieves public HTTPS pages,
  extracts text/title/domain/retrieval time, assigns a heuristic source-quality
  score, checks possible numeric conflicts, and asks the configured model for
  a structured cited digest. Citations are checked against retrieved sources.
  Private/local IPs and unsafe redirects are rejected during page retrieval.
- `brain/semantic_memory.py` adds opt-in embedding ranking, confidence labels,
  provenance, and display-only summarization. `/memory/search` searches only
  user-saved memories. Existing add/delete controls and duplicate checks remain;
  conversations are not automatically saved. `PUT /memory/{id}` supports
  user-controlled edits while preserving identity and rejecting duplicates.
- Browser and Flutter memory panels now include an explicit Edit action that
  uses the same user-controlled update endpoint.

## Architecture diagram

The updated Mermaid diagram is in `docs/ARCHITECTURE_AUDIT.md` under
“Phase 2 architecture update.”

## Tests and verification

- Phase 1 embedding readiness and diagnostics: **7 passed**.
- Phase 1 live provider checks: **5 passed**.
- Full Python suite after all continuation changes: **243 passed in 47.01s**.
- `compileall` completed successfully before the final suite.
- Flutter analysis: **No issues found**.
- Browser JavaScript syntax check (`node --check brain/static/app.js`): passed.
- Memory API/storage regression after adding the UI edit paths: **27 passed**.

## Remaining limitations

1. Ollama remains the only LLM adapter. The provider contract is ready for an
   additional adapter, but none is added without a concrete need and tested
   provider behavior.
2. Brave Search requires `BRAIN_WEB_SEARCH_PROVIDER=brave` and a user-provided
   `BRAIN_BRAVE_SEARCH_API_KEY`. NewsAPI remains the default and requires its
   existing API key. Search freshness and source quality depend on the selected
   provider; page-quality scores and numeric conflict checks are heuristics,
   not independent fact verification.
3. The registry exposes read-oriented browser, Gmail search, Calendar, news,
   and allow-listed project MCP operations. No email sending or other
   consequential external write is registered, so the approval path is
   implemented but no such write action is available to execute.
4. Cancellation transitions task state immediately and is checked between
   calls. A synchronous integration already in progress cannot be forcibly
   interrupted; current registered tool operations are read-only and have
   bounded network timeouts.
5. Semantic memory embeds records at request time and does not persist vectors.
   Ranking is tested with controlled fixtures but not yet measured against a
   labeled user memory benchmark.

## Recommended next development phase

The next phase should add benchmarked retrieval/research evaluation and an
optional second LLM provider only if a deployment requirement warrants it.
Before registering any consequential write tool, add provider-specific
idempotency and cancellation support, explicit approval UX in both frontends,
and integration tests proving that denied or failed actions have no side
effects.
