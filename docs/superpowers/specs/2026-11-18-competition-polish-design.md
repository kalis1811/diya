# Competition polish: streaming voice and finished UI

**Date:** 2026-11-18
**Status:** Draft for user review
**Scope owner:** Diya / KALIS Brain (`C:\intern\rag`)

## Problem

Diya already has local speech in and out. On the Flutter client, voice is
push-to-talk and strictly turn-based: the user records an utterance, waits for
transcription, waits for the full text answer to finish streaming, and only
then receives one request for the full answer audio
(`flutter_frontend/lib/src/widgets/chat_page.dart:80`,
`flutter_frontend/lib/src/state/voice_controller.dart:58`). Perceived latency is
therefore the whole answer plus the whole answer's synthesis, even though the
model is incremental.

The web client already proves a faster contract: continuous capture with
silence endpointing posts to `/voice/ask/stream`, and the backend streams
sentence-sized WAV segments while the answer is still being generated
(`brain/static/app.js:152`, `brain/api.py:2218`). The first audio arrives before
the answer is complete, and playback can be interrupted.

For an online competition submission the product must look and sound finished:
fast first audio, clear states, no clipped layout, and repeatable demos.

## Goals

1. Voice mode on Flutter plays Diya's answer sentence by sentence while the
   answer is still streaming, with instant interruption.
2. Cold-start cost is removed from the first demo turn.
3. Real latency numbers exist and are quotable (cold vs warm, first audio,
   total turn).
4. The Ember-night UI is verified on a running build at demo sizes and any
   clipping or hidden-control defects are fixed.
5. A submitted README plus recorded demo can be produced from measured
   behavior, not claims.

## Non-goals

- Hands-free continuous listening, wake word, and barge-in by voice (deferred;
  an explicit stretch item only after streaming lands and is measured).
- Authentication, tenancy, or permission changes. The owner login gate stays.
- Cloud STT/TTS, new model families, or model quality tuning beyond pacing.
- Tamil model downloads during this work. English is the submission path
  unless the user installs the Tamil voice explicitly.
- Arbitrary refactors of unrelated modules.

## Architecture

Three changes, from server to client:

### Backend: warm-up and timing

- On application startup, preload the configured STT engine and run one
  throwaway Piper synthesis whose output is discarded. Failures are logged and
  must not prevent the API from starting; voice endpoints keep their existing
  503 behavior when unavailable.
- Add `transcribe_ms` to the `transcript` SSE event in `/voice/ask/stream`.
- Add `voice_total_ms` to the `final` event alongside the existing
  `time_to_first_audio_ms` (`brain/api.py:2302`).
- Optional disk cache for synthesized speech keyed by
  `(text, language, voice, length_scale)` under the existing storage area, with
  a bounded size and safe write-then-rename semantics. A cache failure is a
  miss, never an error.

The SSE contract itself does not change shape; clients that ignore new fields
stay compatible.

### Flutter: streaming voice turn

- `DiyaApiClient.voiceAskStream(wav, language, history, conversationId,
  deepThink)` posts multipart to `/voice/ask/stream` and yields typed events:
  `transcript`, `delta`, `audio`, `speech_error`, `final`, `error`. The SSE
  line-parsing used by `queryStream` (`flutter_frontend/lib/api_client.dart:194`)
  is extracted into one helper used by both.
- `ChatController` owns the turn: the transcript inserts the user message,
  deltas append to one assistant message, and `final` closes it. The message
  model, scroll behavior, and error banner are the existing ones.
- `VoiceController` owns capture and playback:
  - A serial audio queue starts the first segment as soon as it arrives and
    plays later segments back to back.
  - States are explicit: `ready`, `listening`, `transcribing`, `thinking`,
    `speaking`, plus error. The UI renders from this state, not from ad-hoc
    booleans.
  - Barge-in: while speaking, activating the orb stops playback and cancels the
    stream subscription. The backend already persists interrupted turns
    (`brain/api.py:2322`).
  - `speech_error` keeps the text answer and surfaces a non-blocking message;
    audio failure never swallows the answer.
- Per-message replay keeps `/voice/tts`. Voice mode no longer waits for the
  full answer before speaking.

### UI: match the Sanctuary of Thought design

The visual contract is the Stitch export at
`C:\Users\owner\Downloads\stitch_diya_ai_assistant_workspace\stitch_diya_ai_assistant_workspace`
(`sanctuary_of_thought/DESIGN.md` plus nine screen mockups). The working tree
already carries this palette, typeface pair, and pinned 280 px sidebar
(`flutter_frontend/lib/src/theme/diya_tokens.dart:88`,
`flutter_frontend/lib/src/widgets/app_sidebar.dart:69`), so this is a gap audit,
not a reskin.

Decision: **match the mockups on real features only.** Layout, header, sidebar,
conversation cards, voice orb, and knowledge surfaces align to the reference.
Mockup placeholders that do not exist in the product are omitted, not faked:
synthetic VRAM numbers, the dispatch feed, sample documents, and the semantic
cluster map illustration.

- Verify on the running Windows release build at 1440x900, 1200x800, the 920 px
  navigation breakpoint, and a narrow window. Fix overflow, clipping, contrast,
  and any control that disappears instead of dimming with a reason.
- Screens to audit against the reference: chat workspace, new chat, voice
  sanctuary, saved knowledge, loading/connect.
- Voice surface: one state strip driven by the controller state, a microphone
  level indication, a visible stop control whenever audio plays, and transcript
  reveal that does not jump the layout.
- Welcome state: prompt cards plus real state chips (voice, indexed documents,
  local/offline) so a recording needs no presenter preamble.
- Honor reduced-motion settings so screen recordings are stable.
- Colors and spacing come from existing tokens (`diya_tokens.dart`); no new
  hard-coded values. `Manrope` and `JetBrainsMono` are already bundled.

## Data flow

1. User taps the orb; recording starts.
2. User taps again; WAV closes and posts to `/voice/ask/stream`.
3. `transcript` event inserts the user message; state becomes `thinking`.
4. `delta` events grow the assistant message.
5. `audio` events enqueue WAV segments; playback begins on the first one; state
   becomes `speaking`.
6. `final` closes the message and records timings; state returns to `ready`
   after the queue drains.
7. Any interruption cancels the request, stops audio, and keeps the partial
   answer as the backend already persists it.

## Error handling

- STT/TTS unavailable: existing readiness contract; the mic stays disabled with
  an explanatory reason.
- Empty or unintelligible audio: backend 422 message shown in the existing
  error surface; state returns to `ready`.
- Mid-stream failure: text remains, audio stops, one toast; no retry loop.
- Cache or warm-up failure: log only; runtime behavior unchanged.

## Testing

- Python: unit tests for timing fields, warm-up failure tolerance (fake engines),
  and cache hit/miss/failure. Existing suite must stay green.
- Dart: pure tests for the SSE event parser (transcript, delta, audio,
  speech_error, final, malformed lines) and the audio queue ordering and
  interruption using a fake playback.
- Manual: one live recording of a voice turn on the Windows build to confirm
  first audio precedes the end of the text, barge-in stops sound immediately,
  and the UI has no clipping at the listed sizes.
- Metrics: table of cold vs warm runs for time-to-first-audio and total turn,
  English (Tamil only if installed).

## Risks

- The owner login blocks automated live review; the user signs in once per run.
- Two sessions have previously shared this working tree; before edits, confirm
  no parallel session is writing (`git status` and recent file mtimes).
- 4 GB GPU / 16 GB RAM: keep one model loaded, avoid deep-think during recording.
- Per-sentence Piper process spawn may still dominate short answers; if
  measured first audio is unacceptable, a persistent Piper process becomes a
  follow-up, not part of this change.

## Rollout

Work happens on the existing branch in small commits after user approval. The
web client keeps its current behavior; Flutter gains streaming. Demo assets
(script, screenshots, README table) are produced only after measurements exist.
