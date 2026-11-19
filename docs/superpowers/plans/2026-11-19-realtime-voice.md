# Realtime voice mode implementation plan

Spec: `docs/superpowers/specs/2026-11-19-realtime-voice-design.md`

Work inline, one step at a time. Do not commit (owner instruction).

## 1. LLM startup preload

- Add a `brain/voice_warmup`-adjacent preload: one `chat` call with
  `num_predict=1` and `keep_alive=settings.keep_alive` at API startup, behind
  `BRAIN_VOICE_WARMUP` (already exists) or a new `BRAIN_LLM_PRELOAD` (default
  on). Log success/failure loudly; failure must not crash the API but must be
  reported in startup log and `/health` timing notes.
- Verify: restart API, `ollama ps` shows the model before first request,
  first-turn `time_to_first_audio_ms` drops (cold case removed).

## 2. First-clause TTS segmentation

- Extend `SpeechSegmenter` with `first_clause_chars` (default 70): when the
  buffer reaches a comma/semicolon/dash boundary past ~40 chars and under ~90,
  emit it; afterwards use sentence boundaries as today.
- Unit tests: first segment is the clause, order preserved, code blocks and
  JSON still suppressed.

## 3. `brain/voice_session.py`

Pure, testable pieces:

- `EnergyEndpointer`: `push(pcm16_bytes, now_ms) -> Event`
  (`speech_start`, `partial`, `utterance`, `none`), configurable threshold,
  silence, min speech, max utterance; pre-roll included.
- `WakeSpotter`: Vosk grammar recognizer over the same frames; `AcceptWaveform`
  returning wake hits; model resolved via `VoskEngine` path; explicit error if
  missing.
- `VoiceSession`: async loop over input queue, state machine per spec,
  injected callables for `transcribe_pcm(wav)`, `answer_stream(question)`,
  `synthesize(text, language)`, so tests use fakes.
- Barge-in: energy monitor while `speaking`; threshold `barge_threshold`
  (default higher than VAD), sustain `barge_ms` (~300).
- Emits protocol events exactly as specified.

## 4. API wiring

- `POST /voice/session/token` and `WS /voice/session` in `brain/api.py`.
- Wire engine `query_stream` through the same helper used by
  `_voice_stream_response` (SSE parse) or call `engine.query_stream` in a
  thread; preserve conversation persistence and Savage resolution.
- Enforce auth, close 4401, cap session duration and frame size.
- `/health` voice block reports `session: "ready"`.

Tests: `tests/test_voice_session.py`, WS cases in `tests/test_api.py`.
Run `uv run pytest tests/test_voice_session.py tests/test_api.py`.

## 5. Flutter client

- Add `web_socket_channel` dependency.
- `mic_capture_io.dart`: `startMicStream()` using `record.startStream` PCM16
  16 kHz; stub returns null.
- `api_client.dart`: `openVoiceSession()` -> channel + parsed `VoiceEvent`s;
  token fetch with existing Basic auth.
- `voice_controller.dart`: session states, send frames, play returned WAV
  segments on a serial queue, stop on `interrupted`, expose wake/hands-free.
- `voice_conversation_screen.dart`: orb taps start/stop session, wake toggle,
  status/hints, interrupt pill, keep text composer.
- Tests: update `voice_ask_client_test.dart`, add WS event parsing test; run
  `flutter analyze` and `flutter test`.

## 6. Web client

- `app.js`: fetch token, open WS, stream mic frames via AudioWorklet or the
  existing ScriptProcessor, keep `echoCancellation: true`.
- Keep `/voice/ask/stream` fallback when WS is unavailable or token fails.
- Verify in a browser over Tailscale HTTPS; manual checks listed in README.

## 7. Verification

- `uv run pytest` (expect only the known NO_PROXY env failures).
- `flutter analyze`, `flutter test`, release rebuild, relaunch.
- Measure warm first audio via the WS `final.timing`; update
  `docs/voice-latency.md`.
- Manual: barge-in with headphones, wake word, hands-free loop, phone over
  Tailscale, Savage on/off, apology turns mode off.
