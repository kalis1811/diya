# Diya advanced-agent audit and implementation plan

**Audit date:** 2026-11-18  
**Scope:** Repository architecture, backend chat and voice routes, model/provider
boundary, memory and retrieval, task orchestration, browser and Flutter clients,
and existing tests/docs. This audit does not claim physical-device or live-model
quality measurements.

## Existing architecture

```mermaid
flowchart LR
  Browser[Browser UI] --> API[FastAPI composition root]
  Flutter[Flutter chat and voice UI] --> API
  API --> Router[Request routing and context]
  Router --> Chat[BrainEngine / Ollama chat]
  Chat --> RAG[Qdrant dense + BM25 retrieval]
  API --> Memory[User-controlled memory]
  API --> Speech[Local STT and Piper TTS]
  API --> Research[WebResearch providers]
  API --> Planner[AgentPlanner]
  Planner --> Registry[Typed ToolRegistry]
  Registry --> Executor[Permission-gated AgentExecutionEngine]
  Executor --> Ledger[Caretaker task ledger]
```

- Chat runs through FastAPI and a provider-neutral `LLMProvider` contract. The
  factory currently constructs Ollama only; the configured Nemotron model is
  local. The contract exposes streaming, structured output, tool-call, and
  thinking capabilities, but only the Ollama adapter is implemented.
- Local knowledge uses Qdrant dense vectors plus BM25 hybrid retrieval. Personal
  memories are user-controllable and conversation history is bounded. MongoDB
  is optional for conversation persistence; local memory/task fallbacks exist.
- A typed `ToolRegistry`, `AgentPlanner`, permission manager, task executor,
  result verifier, rate limiter, cancellation, and audit ledger already exist
  for explicitly planned tasks. The ordinary chat response loop does not yet
  ask the model for general tool calls and feed tool results back into chat.
- Web research has provider adapters, HTTPS page retrieval, source filtering,
  citations, and an abstaining fallback. Search-provider availability and
  full-page coverage depend on local configuration.
- Voice uses local Vosk or optional Faster-Whisper STT and Piper TTS. The browser
  has continuous capture, endpointing, streamed replies, and interruption.
  Flutter currently records one turn, sends it, then speaks the completed reply;
  it lacks an opt-in hands-free listen/respond loop and its mic control is
  disabled during playback.
- The backend API module remains the composition root for routing and several
  domain handlers. The UI exposes basic chat, voice, memory, knowledge, and task
  surfaces. Existing tests include Python, browser JavaScript, and Flutter API
  and chat-controller tests; physical voice/device quality is not measured.

## Gap analysis

| Area | Existing base | Main gap |
|---|---|---|
| Agent routing | Deterministic intent/source routing and task planner | Normal chat cannot select a registered tool, return its result to the model, and continue within a bounded loop. |
| Tool safety | Typed schemas, permission levels, timeouts, approvals, cancellation, verification | Tool calls are available to planned tasks, not yet a general chat orchestration path; arbitrary Python execution is intentionally absent. |
| Context | Bounded multi-turn context, local documents, memories | No automatic conversation summary/compaction policy for long sessions. |
| Providers | `LLMProvider` abstraction and capability metadata | Ollama is the only adapter; provider fallback and model switching are not implemented. |
| Voice | Local STT/TTS, browser hands-free flow, Flutter voice screen | Flutter needs explicit opt-in auto-listening, interruption while speaking, and accurate playback lifecycle state. Tamil quality and hardware latency still need device evaluation. |
| Status | Chat busy indicator and task lifecycle/status endpoints | Chat lacks a clear event stream for planning/tool/processing states. Status must describe actions without showing private reasoning. |
| Evaluation | Unit/API tests and local model evaluation scripts | No maintained task-quality benchmark or physical voice metrics report. |

## Proposed architecture

Keep the current local-first stack and add narrow interfaces around existing
components:

1. **Input/session layer:** normalize text or speech, validate request limits,
   and attach only bounded recent history plus relevant memory/document context.
2. **Router:** choose direct answer, local retrieval, web research, an existing
   deterministic integration, or an allow-listed tool. Personal facts resolve
   from local sources before any web request.
3. **Agent loop:** when a model supports structured tool calls, validate each
   call against the registry and permission policy; otherwise use the existing
   planner/orchestrator. Bound iterations, tool timeouts, output size, retries,
   and cancellation. Require confirmation for consequential actions.
4. **Response layer:** pass results back to the model, validate the final
   response, retain citations/status, and stream concise user-visible activity
   events. Keep chain-of-thought private.
5. **Voice client:** use the same chat session/context and backend routing as
   text. Make hands-free listening explicit and visible, stop capture on exit,
   allow the user to interrupt speech, and preserve text fallback.
6. **Provider layer:** retain Ollama as default; implement another provider
   only behind `LLMProvider` and explicit capability checks. Do not assume tool
   calling or structured output is supported by every model.

## Implementation roadmap

1. **Flutter voice conversation:** add an opt-in hands-free loop, speak-finished
   state, mic interruption during speech, and lifecycle cleanup. Preserve the
   current one-turn voice flow when hands-free is off.
2. **Chat activity events:** define bounded SSE status events for understanding,
   planning, tool execution, result processing, and completion; render them in
   browser and Flutter without exposing internal reasoning.
3. **General chat tool loop:** bridge model tool calls to the existing registry
   with capability gating, permission checks, iteration/time limits, cancellation,
   approval gates, and error recovery. Keep ordinary direct answers unchanged.
4. **Context and memory:** add explicit user-approved summaries, provenance,
   deletion controls, and a token/context budget policy; do not silently store
   sensitive data or fine-tune on conversations.
5. **Provider expansion:** add a provider only after a configuration and
   compatibility test matrix exists; keep provider fallback opt-in and
   preserve Ollama behavior.
6. **Evaluation and reliability:** maintain tests for routing, memory, tools,
   voice interruption, permissions, and failures; separately measure latency,
   tool success, task completion, and audio quality on target hardware.

## File-level plan

| Phase | Primary files | Purpose |
|---|---|---|
| 1 (implemented first) | `flutter_frontend/lib/src/state/voice_controller.dart`, `flutter_frontend/lib/src/widgets/voice_conversation_screen.dart`, `flutter_frontend/test/voice_controller_test.dart` | Playback completion tracking, explicit auto-listen loop, interruption and cleanup. |
| 2 | `brain/api.py`, `brain/engine.py`, `flutter_frontend/lib/api_client.dart`, `flutter_frontend/lib/src/state/chat_controller.dart`, `brain/static/app.js`, `flutter_frontend/lib/src/widgets/thinking_indicator.dart` | Status event contract and client presentation. |
| 3 | `brain/llm.py`, `brain/ollama_client.py`, new `brain/chat_agent.py`, `brain/tool_registry.py`, `brain/api.py`, tests | Capability-gated bounded tool loop using existing registry and policy. |
| 4 | `brain/memory.py`, `brain/storage.py`, `brain/api.py`, `brain/persona.py`, UI memory surfaces | User-controlled summarization, provenance, and context budgeting. |
| 5 | `brain/llm.py`, `brain/config.py`, provider adapters, tests/docs | Optional additional provider adapter and safe compatibility behavior. |
| 6 | `tests/`, `flutter_frontend/test/`, `tests/js/`, `docs/AGENT_EVALUATION.md` | Regression suites and measured evaluations. |

## First increment acceptance criteria

- Hands-free mode is off until the user enables it.
- When enabled, Diya listens after the user enables the mic, speaks the answer,
  and starts listening again after playback completes.
- The user can tap the mic while Diya is speaking to stop playback and begin a
  new recording.
- Exiting the voice screen or disabling hands-free stops any active capture.
- Playback state returns to idle when audio finishes; errors do not leave the
  UI stuck in a speaking state.
- Existing text chat, language selection, one-turn recording, and API routes
  remain compatible.

## Progress

- **Phase 1 implemented:** Flutter voice has an explicit hands-free headset
  control, auto-listens again after Piper playback finishes, permits a mic tap
  to stop playback and begin a new capture, and stops capture/playback when the
  voice screen is closed. Audio playback completion now resets the UI state;
  stale TTS responses are ignored after cancellation.
- **Phase 1 checks:** Flutter tests cover playback completion, stale-audio
  cancellation, hands-free re-listening, and interruption. These checks do not
  measure physical microphone echo handling, acoustic barge-in detection, or
  end-to-end speech latency. Flutter has push-to-talk interruption; automatic
  voice-activity interruption while the mic is closed is not implemented.
- **Phase 2 implemented:** streamed responses can report public activity labels
  such as checking saved knowledge, searching reliable web sources, and
  preparing an answer. Flutter shows the current label while waiting for the
  first answer text, then clears it when the turn completes. These labels never
  expose hidden chain-of-thought.
- **Phase 2 client coverage:** The browser text chat now consumes `/query/stream`, and the browser voice stream forwards status events without treating them as errors. Both browser surfaces show a concise progress label; Flutter shows the same status contract.
- **Phase 3 implemented in part:** `brain/conversational_agent.py` adds bounded native tool calling plus a structured-output fallback. It executes only explicitly supplied read-only registry tools, validates tool arguments and outputs, caps rounds and calls, bounds tool output, and treats tool data as untrusted. Live web-research chat can use this bridge; when capability discovery, selection, validation, or execution fails, Diya falls back to the existing research route. The task planner remains the route for multi-step tasks that need explicit approval and audit history.
- **Phase 3 limits:** Ordinary chat currently routes model-selected calls only to the registered web research tool. Gmail, calendar, memory, and knowledge remain on their existing specialized paths; arbitrary shell and code execution are still not available. A second provider is not implemented.
- **Stitch redesign:** Reviewed the user-provided Stitch archive and its `DESIGN.md`. Flutter now follows its charcoal/plum/sage/gold palette, 280 px labeled desktop sidebar, calmer backdrop, centered wider composer, four-card new-chat grid, and responsive searchable/filterable Saved Knowledge cards backed by actual file data. The dedicated voice screen remains connected to actual Piper/Vosk controls. Mock model names, fabricated metrics, invented files, unsupported privacy claims, and hidden-reasoning UI in some Stitch iterations were excluded. Stitch does not live-sync its project into Flutter; these UI patterns were translated manually. Stitch project: https://stitch.google.com/projects/12848706632970066754
- **Latest verification:** Full backend suite passes (306 tests; one expected invalid-provider fallback warning); Flutter tests pass (6), Flutter analysis is clean, and the Windows release builds. Browser JS tests pass (9); `node --check brain/static/app.js` and `git diff --check` pass. These results do not measure live-model answer quality or physical voice behavior.
