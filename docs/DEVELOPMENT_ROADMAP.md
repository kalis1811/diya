# Diya AI Development Roadmap

**Created:** 2026-11-15  
**Starting point:** [Architecture audit](ARCHITECTURE_AUDIT.md)  
**Approach:** Preserve existing behavior and ship in small, testable slices.

Diya already has a local GenAI core. The roadmap fills the gaps around its
model, retrieval, memory, voice, web research, and controlled task execution.
Each milestone should have focused tests and a short status update before the
next one begins.

## Order of work

### 1. Stabilize configuration and test gates

**Why first:** A valid SIE setup currently causes the live Ollama tests to skip,
and model readiness reporting does not check the selected SIE service.

- Make test readiness backend-aware: verify chat model in Ollama and only check
  embeddings in Ollama when `embed_backend=ollama`; add an SIE readiness check
  for the SIE path.
- Align README, `.env.example`, runtime settings, setup scripts, and diagnostics
  with the user's active configuration without copying private `.env` values.
- Record explicit model/provider capabilities rather than inferring features
  from loose model-name prefixes.
- Acceptance: live tests report why they skip, work under Ollama and SIE configs,
  and never require optional remote services for ordinary unit tests.

### 2. Formalize the local model boundary

- Introduce a narrow chat-provider protocol around current Ollama chat,
  streaming, cancellation, health, and optional tool calls.
- Keep Ollama and Nemotron as the default; add another provider only when a
  concrete user need justifies its dependency and runtime cost.
- Make structured outputs schema-specific and validated; preserve the existing
  email-draft contract and ordinary text responses.
- Verify Nemotron tool-call behavior against the installed Ollama model using
  the existing isolated mock-task harness; never execute a returned call during
  capability evaluation.
- Add retry only for classified transient failures, with bounded attempts and
  clear timeout behavior. Do not retry validation errors or tool actions.
- Acceptance: provider contract tests, streaming compatibility tests, tested
  model capability report, and no change to existing API response contracts.

### 3. Complete user-controlled memory lifecycle

- Keep explicit fact, preference, correction, and example types and existing
  add/list/delete controls.
- Add provenance and confidence fields for inferred or unverified entries;
  avoid storing sensitive content by default.
- Improve retrieval with a measured relevance score; compare lexical/topic
  matching with embedding search before adding vector memory.
- Add explicit edit/update and duplicate/near-duplicate behavior, plus an
  optional user-approved summary flow.
- Acceptance: tests prove memory can be inspected, edited, deleted, scoped, and
  prevented from overriding a newer instruction.

### 4. Harden and evaluate RAG

- Retain current ingestion, PDF/OCR, Qdrant, and BM25 pipeline.
- Add fixtures for supported formats and scanned pages; verify deletion,
  replacement, duplicate, and failed-ingestion behavior.
- Treat every retrieved chunk as untrusted evidence, preserve the existing
  prompt-injection rule, and test malicious document text.
- Evaluate retrieval recall, ranking, citation correctness, and refusal on an
  owner-curated dataset. Add reranking only if measurements show a benefit.
- Acceptance: quality metrics and citations are reproducible; source uncertainty
  is visible to users.

### 5. Build a bounded agent execution layer

- Connect the caretaker ledger to a registry of typed, allow-listed tools.
- Keep answer-only and suggest-only behavior as defaults; require explicit
  approval for consequential actions.
- Add cancellation, per-task time/resource limits, idempotency where possible,
  structured execution logs, and independent result verification.
- Start with reversible, low-risk local tasks. Do not add arbitrary shell,
  filesystem, or OS access.
- Treat web pages, documents, and model-generated tool arguments as untrusted;
  validate every call against application-owned schemas and policy.
- Acceptance: safety tests cover disallowed tools, malformed arguments,
  approval-required actions, cancellation, retry safety, and false success.

### 6. Add cited web research

- Create a provider adapter for search, bounded page retrieval, and source
  metadata. Keep user-requested web research separate from general model
  knowledge and from the existing NewsAPI headlines path.
- Require citations that resolve to fetched sources; report unavailable search
  clearly. Detect source conflicts and cap page size and fetch time.
- Ask before consequential external actions; search itself stays read-only.
- Acceptance: mocked search tests, extraction limits, prompt-injection fixtures,
  citation validation, and evaluation against current-information questions.

### 7. Close voice gaps

- Preserve Vosk as the lightweight English option and Faster-Whisper as the
  optional multilingual path.
- Make language selection/detection visible and consistent across browser and
  Flutter. Add Tamil TTS only after reviewing voice licensing, packaging,
  quality, and latency on the target machine.
- Bring cancellation/interruption state parity to Flutter if device tests
  confirm it is needed. Keep wake-word activation optional and off by default.
- Acceptance: English, Tamil, and mixed-language test recordings; noise,
  endpointing, false-interrupt, and latency measurements on actual devices.

### 8. Security, reliability, and UI completion

- Add request rate limits and auth-failure handling, audit sensitive actions,
  and document LAN firewall and HTTPS configuration.
- Keep direct network exposure opt-in. Validate network bindings, uploaded
  files, OAuth redirects, and secrets handling. Continue using OS key storage for
  OAuth tokens.
- Add UI visibility for selected model, active STT/TTS, task state, approvals,
  and service health without exposing internal reasoning traces.
- Acceptance: threat-focused API tests, UI checks at desktop/mobile sizes, and
  documented recovery steps.

### 9. Quality and performance evaluation

- Extend the existing model-evaluation harness with versioned, owner-reviewed
  datasets for answer quality, tool calls, retrieval, memory, and refusal.
- Track first-token/audio latency, total latency, token speed, memory use,
  failures, and task completion. Label estimates separately from measurements.
- Do not train on conversations automatically. Require review and approval for
  evaluation-set additions, fine-tuning, or model replacement.
- Acceptance: repeatable reports for the available machine and regression
  thresholds for every feature claimed as complete.

## Delivery rules

1. Work one milestone at a time and confirm its tests before continuing.
2. Preserve existing API/UI behavior unless a migration is documented.
3. Prefer optional adapters and local defaults; avoid needless dependencies.
4. Do not treat model output as authorization or proof of success.
5. Update [implementation status](IMPLEMENTATION_STATUS.md) and the relevant
   operator documentation after each milestone.
