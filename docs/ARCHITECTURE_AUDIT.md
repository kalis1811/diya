# Diya AI Architecture Audit

**Audit date:** 2026-11-15  
**Scope:** Current.checkout, configuration loaded from the project `.env`, local
Ollama model inventory, Python and JavaScript tests, and the repository
documentation. This is an architecture and feature audit, not a security
penetration test or a physical-device evaluation.

## Summary

Diya is already a local GenAI assistant with a working application around an
LLM: FastAPI serves browser and Flutter clients; Ollama runs the configured
Nemotron model; LlamaIndex and Qdrant provide dense retrieval; BM25 adds lexical
retrieval; MongoDB stores conversations when available; local JSON provides
memory and task fallbacks; and local speech engines support voice input and
output. Gmail, Calendar, NewsAPI, and MCP features are optional integrations.

The configured chat model is `hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M`.
`scripts/check_models.py` confirmed that exact chat model is installed in the
local Ollama instance on the audit date. This matches the checked-in default.
The active local embedding configuration is different from the README default:
it uses the SIE backend with `sentence-transformers/all-MiniLM-L6-v2`. The
README describes Qwen through Ollama as the default and BAAI/bge-m3 as its SIE
example. See [the NVIDIA model card](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB)
for the model's advertised tool-use capabilities; Diya's current general tool
framework remains limited, as described below.

The largest architectural gap is not the absence of GenAI. It is the lack of a
clear, provider-neutral boundary between model calls, retrieval, policy, and
tools. The main API module owns a large amount of routing and domain logic, and
the autonomous task ledger records plans and approvals but does not execute
tasks. Build the next capabilities around existing working code rather than
replacing it.

## System map

```mermaid
flowchart LR
  Browser[Browser UI<br/>HTML, JS, CSS] --> API[FastAPI<br/>brain/api.py]
  Flutter[Flutter Windows / Android] --> API
  API --> Engine[BrainEngine<br/>brain/engine.py]
  Engine --> Ollama[Ollama<br/>Nemotron chat model]
  Engine --> Qdrant[Local Qdrant<br/>dense vectors]
  Engine --> BM25[BM25 lexical search]
  Ingest[Document ingestion + OCR] --> Qdrant
  Ingest --> Embed[Ollama embeddings or SIE]
  API --> Memory[MemoryStore<br/>local JSON]
  API --> Mongo[MongoDB<br/>optional conversations]
  API --> Voice[STT: Vosk / Faster-Whisper<br/>TTS: Piper]
  API --> Integrations[Gmail / Calendar / NewsAPI]
  Engine --> MCP[Optional MCP reasoning<br/>+ read-only project tools]
  API --> Tasks[Caretaker ledger<br/>local JSON, approvals, reminders]
```

## Phase 2 architecture update

```mermaid
flowchart LR
  Browser[Browser UI] --> API[FastAPI]
  Flutter[Flutter UI] --> API
  API --> Reason[ReasoningPipeline]
  Reason --> Engine[BrainEngine]
  Engine --> Contract[LLMProvider contract]
  API --> Contract
  Contract --> Ollama[Ollama adapter<br/>Nemotron default]
  Engine --> Qdrant[Qdrant dense retrieval]
  Engine --> BM25[BM25 lexical retrieval]
  API --> Registry[Shared ToolRegistry]
  Registry --> Existing[Browser allowlist / Gmail / Calendar / NewsAPI / project MCP]
  API --> Executor[AgentExecutor]
  Executor --> Ledger[CaretakerLedger<br/>approval + evidence]
  Executor --> Registry
  API --> Research[WebResearch<br/>NewsAPI or Brave + HTTPS retrieval + citations]
  API --> Planner[AgentPlanner<br/>structured typed plans]
  Planner --> Contract
  Planner --> Registry
  API --> Memory[User controlled MemoryStore]
  API --> Semantic[SemanticMemoryRetriever<br/>configured embeddings]
  API --> Voice[STT / TTS]
```

The public BrainEngine query and streaming paths now pass through the reasoning
pipeline. Existing deterministic routing remains inside the pipeline's
execution stage. Registry tools currently expose read-only browser, Gmail
search, Calendar reads, NewsAPI, and read-only project MCP tools. Research
supports NewsAPI or optional Brave Search, followed by public HTTPS retrieval,
redirect/IP checks, conflict screening, and citation validation.

## Component inventory

| Area | Current implementation | Audit status |
|---|---|---|
| API | FastAPI entry point and route composition in `brain/api.py`; serves static browser assets and JSON/SSE endpoints. | Working, but API module combines routing, orchestration, and domain handlers. |
| Browser client | `brain/static` HTML/CSS/JS; authenticated API calls, streaming, local voice capture/VAD and playback. | Working; physical audio quality and latency are not measured here. |
| Flutter client | `flutter_frontend`; shared chat and voice state, Windows/Android UI, memory/knowledge/integration/reminder sheets. | Present; no Dart test files were found. |
| Chat model | `OllamaClient` calls Ollama `/api/chat`, supports streaming, optional `think`, token limits, and passing tools. | Nemotron model is installed and configured; provider is Ollama-specific. |
| Model configuration | `BRAIN_LLM_MODEL`, host, GPU layers, and generation settings load from environment / `.env`. | Model can be changed in config and restarted; no in-app model selector or provider adapter. |
| Reasoning | Deterministic logic helpers, persona rules, optional Sequential Thinking MCP on complex requests. | Useful foundation; not a general confidence/self-check/contradiction pipeline. |
| Tools and actions | Allow-listed browser handoffs; Gmail read/search and unsent draft; read-only Calendar; NewsAPI; bounded Sequential Thinking and read-only project tools. | No unrestricted shell tool. There is no general tool registry shared by chat and the caretaker ledger. |
| RAG | Ingestion for docs/web/chat exports, PDF extraction and optional OCR, sentence chunking, local Qdrant vectors, BM25 and reciprocal-rank fusion, source metadata. | Strong foundation; no reranker and no measured retrieval evaluation in this audit. |
| Memory | User-controlled facts, preferences, corrections, and examples with scopes, duplicate checks, recall, add/delete API/UI. | Persistent local JSON or Mongo-backed memory; recall is keyword/topic based rather than vector-semantic. |
| Conversation storage | MongoDB is optional for history; browser context is bounded and supplied when Mongo is unavailable. | History is capped for model context (up to 8 messages, each up to 2,000 characters). |
| Voice | Vosk STT, optional Faster-Whisper, Piper TTS, browser continuous capture with RMS VAD and segmented playback; Flutter recording/playback. | English is the default. Tamil STT needs Faster-Whisper assets/config; Tamil TTS needs an installed compatible voice. No wake-word support. |
| Integrations | Google OAuth uses PKCE and Windows Credential Manager; Calendar is read-only; Gmail can save drafts but not send; NewsAPI key is environment configured. | Optional and user-connected; outbound actions are bounded. |
| Tasks | `CaretakerLedger` records objective, scope, steps, approvals, evidence, statuses, and events. Reminder notifications are local. | State-management and permission policy exist; no task execution engine or scheduler for arbitrary work. |
| Security | Basic auth on app routes; `/health` and OAuth redirect are exceptions; CSP and other headers; input/file/audio limits; project tools are read-only; prompt says retrieved context is evidence, never instructions. | Good local-app baseline; no API rate limiting, no TLS on direct LAN HTTP, no broad security test suite. |
| Packaging | `uv`/Python, optional Docker MongoDB/SIE, Windows batch launcher; Python 3.11+, Flutter and Visual Studio for Windows client. The launcher uses `scripts/watchdog_api.py` to restart the API after unexpected process exits. | Local-first; optional Sequential Thinking requires Node/npm and downloads its MCP package at runtime. Watchdog recovery has no dedicated test yet. |

## Model and GenAI foundation

- The active model name matches the local Ollama inventory and checked-in
  Nemotron default. The application does not independently verify runtime model
  context length, architecture, or GPU placement.
- NVIDIA's model card describes this Nemotron variant as text-in/text-out and
  advertises multi-turn tool use. The current Ollama adapter parses returned
  `tool_calls` for the optional MCP flow, but normal chat does not offer a
  generic function-calling path. Runtime tool-call quality was not measured.
- `think` is enabled by `should_use_deep_thinking` for explicit extra-thinking
  requests and recognized complex prompts when the adapter marks the model as
  thinking-capable. Nemotron 3.5 Bolt E4B is recognized from NVIDIA's documented
  thinking mode; an unsupported-thinking response disables it for that runtime.
- JSON output is used for the email-draft generation path and validated by a
  parser. There is no general structured-output contract for other features.
- Error conversion exists for Ollama and embeddings. The Ollama client does not
  retry transient failures; SIE embedding requests honor HTTP 503 `Retry-After`
  for a bounded model-load window.
- No general model-provider interface exists. A future provider boundary should
  preserve Ollama as the default and keep model capability detection explicit.

## Findings to address

### High priority

1. **Embedding configuration and live-test guard disagree.** The active config
   uses SIE and an SIE model ID, while `tests/test_live.py` always checks that
   both the chat and embedding model appear in Ollama `/api/tags`. That can
   make live tests skip for a valid SIE configuration. `scripts/check_models.py`
   correctly checks only the chat model when SIE is selected, but does not
   verify SIE readiness/model availability.
2. **Model selection and provider are coupled.** Model name is configurable,
   but the Ollama wire format is embedded in `OllamaClient`; there is no provider
   contract or UI model switch. Capability behavior is hard-coded by model name.
3. **Agent task state is not an executor.** The caretaker records state and
   enforces approval/evidence transitions, but no allow-listed executor,
   cancellation mechanism for work, or result verifier is connected to it.
   Keep this distinction clear in UI and documentation.

### Medium priority

4. **Large orchestration module.** `brain/api.py` is the composition root and
   contains routing plus reminders, calendar, Gmail draft, and query handling.
   Extract only when a concrete change needs a boundary; do not rewrite it all.
5. **Current-information research is incomplete.** Google/YouTube search
   commands open a browser. NewsAPI can fetch headlines. There is no general
   website fetch, source-quality comparison, or cited web-research pipeline.
6. **Memory features are useful but limited.** Memory is user-controlled and
   typed/scoped, but topic and overlap matching are not semantic retrieval;
   there is no automatic summarization or inference confidence provenance.
7. **Voice language parity is incomplete.** Default Vosk and Piper assets are
   English. Tamil/mixed-language support depends on optional local models and
   has not been evaluated for recognition accuracy or speech quality. Wake-word
   activation is absent.
8. **Security hardening remains.** There is no rate limiter. Phone mode binds
   to all interfaces for the session and depends on Windows Firewall scope;
   Basic authentication over LAN HTTP does not encrypt credentials. Keep loopback
   as the default and require HTTPS for remote access.
9. **UI and backend feature parity.** The browser UI has continuous listening;
   Flutter voice supports recording/auto conversation but does not currently
   provide the same continuously listening and interruption behavior.

### Lower priority / measurement gaps

10. **No complete evaluation loop.** Unit/API tests exist, and
    `scripts/evaluate_local_models.py` can exercise tool-call tasks with canned
    mocks, but no local-model evaluation report or human-scored dataset was
    produced in this audit.
11. **Operational metrics are partial.** The app reports request timings and
    token speed where Ollama provides them, but RAM/VRAM, end-to-end voice
    latency, failure rates, and task completion quality are not continuously
    measured.
12. **Production readiness is intentionally limited.** README identifies Diya
    as a prototype; direct LAN mode is HTTP and optional external integrations
    need user-managed credentials and services.

## Baseline validation

- `scripts/check_models.py`: local Ollama reported the configured Nemotron chat
  model installed; active embeddings are SIE with
  `sentence-transformers/all-MiniLM-L6-v2`.
- Python: `.venv\Scripts\python.exe -m pytest -q` — **201 passed, 5 skipped**.
  The five live-model tests were skipped. Their readiness guard requires the
  embedding model in Ollama even when the configured backend is SIE, so this
  config is not currently eligible for those live tests.
- JavaScript: `node --test tests/js/voice_capture.test.cjs
  tests/js/request_guard.test.cjs tests/js/audio_diagnostics.test.cjs` — **9
  passed**.
- No Flutter `*_test.dart` files were present. No Flutter build, real speech
  session, model quality benchmark, or device latency measurement was performed.

## Workspace note

The checkout already contained extensive modified and untracked files before
this audit, including backend, Flutter, tests, documentation, and the watchdog
added in the prior request. The audit preserves those changes. Findings describe
the working tree as inspected on 2026-11-15; they should not be read as a clean
upstream-branch diff review.
