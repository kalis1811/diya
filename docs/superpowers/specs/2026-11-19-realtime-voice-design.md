# Realtime speak-to-speak voice mode

Date: 2026-11-19

## Goal

Turn voice mode from record-and-upload into a continuous conversation that feels
like top-tier voice assistants while staying fully local:

- interrupt Diya by talking (barge-in)
- wake word "hey diya" when the always-listening toggle is on
- warm first audio around 1.5-2 s instead of 2.8-5.3 s

## Non-goals

- No cloud speech-to-speech; audio never leaves the owner's machine.
- No GPU Whisper. Measured: CUDA inference fails today with
  `Library cublas64_12.dll is not found or cannot be loaded`, and only ~900 MiB
  VRAM is free while the LLM is resident.
- No Tamil wake word in the first version; English only.
- The legacy `/voice/ask/stream` upload path stays as a fallback.

## Measured baseline (2026-11-19, RTX 3050 4 GB, 16 GB RAM)

| Item | Value |
| --- | --- |
| LLM offload | 97% GPU, 2.5 GB resident, ~20 tok/s |
| LLM cold load | 25.6 s |
| LLM first token (loaded) | 0.21 s |
| Whisper `small` CPU int8 | 1.93 s for 7.9 s audio (beam 1) |
| Whisper `small` CUDA | load OK, inference fails (missing cuBLAS) |
| Free VRAM with LLM loaded | ~900 MiB |

## Architecture

One authenticated WebSocket carries a voice session; thin clients stream mic
audio and play returned WAV segments.

### Auth

Browser WebSockets cannot send Basic auth. Add
`POST /voice/session/token` (owner admin auth). It returns a single-use token
valid 60 s. `WS /voice/session?token=...` consumes it. Clients that can set
headers (Flutter) may send Basic auth instead. Reject with close code 4401
before accepting.

The existing HTTP admin middleware does not cover the WebSocket scope, so the
endpoint validates auth itself.

### Client -> server

- JSON `hello`: `{language, wake, hands_free, conversation_id, savage}`
- Binary frames: 16 kHz mono PCM16 little-endian
- JSON `stop`: finish the utterance now (push-to-talk)
- JSON `interrupt`: stop generating/speaking (button)
- JSON `mode`: update `wake` / `hands_free` mid-session

### Server -> client

`status` (wake_listening | listening | thinking | speaking | idle), `wake`,
`partial`, `transcript`, `delta`, `audio` (base64 WAV, one per clause),
`interrupted`, `final` (sources + timing), `error`.

### State machine

`idle -> wake_listening -> listening -> thinking -> speaking -> listening`

- Wake spotter (Vosk grammar: "hey diya", "hi diya", "okay diya", `[unk]`)
  runs only in `wake_listening`.
- Endpointing uses an energy VAD in the session: speech starts above the
  threshold, ends after `silence_ms` (default 450) with at least
  `min_speech_ms` (default 250) voiced.
- On endpoint, Faster-Whisper (CPU int8, beam 1) produces the final transcript;
  Vosk partials are shown only as feedback.
- The answer uses the existing engine stream, including Savage mode and
  grounded refusals, so wording guarantees still hold.
- `SpeechSegmenter` speaks the first clause early (comma/semicolon boundary,
  ~60-90 chars) then normal sentences.

### Barge-in

The mic stays open during `speaking`. If speech exceeds the barge threshold for
~300 ms, the session cancels the engine stream and TTS queue, emits
`interrupted`, and returns to `listening` with the current buffer reset.

Echo policy: browsers get `echoCancellation: true`; Flutter desktop has no AEC,
so the barge threshold is higher and speakers may misfire. Headphones are the
reliable path and will be documented.

### Latency plan

1. Preload the LLM with a 1-token request at API startup and keep `keep_alive`.
2. Whisper beam 1, `vad_filter=false` (endpointing already done).
3. First-clause TTS.
4. Report `wake_ms`, `endpoint_ms`, `transcribe_ms`, `first_token_ms`,
   `first_audio_ms` in `final.timing`.

### Failure handling

- Missing Vosk model disables the wake toggle with an explicit status; it must
  not silently claim to listen.
- Whisper/TTS failures emit `error` events and reset to `listening`; no silent
  fallback.
- Ollama down emits `error` with the service address, matching current API
  behavior.

## Files

- `brain/voice_session.py` (new): endpointer, wake spotter, session loop.
- `brain/api.py`: WS endpoint, token endpoint, LLM preload.
- `brain/speech_stream.py`: clause-level first segment.
- `brain/config.py`: silence/min-speech/barge settings.
- Flutter: `api_client.dart`, `voice_controller.dart`,
  `voice_conversation_screen.dart`, `mic_capture_io.dart`.
- Web: `brain/static/app.js` (streams to WS, keeps old path fallback).
- Tests: `tests/test_voice_session.py`, `tests/test_api.py` WS cases, Flutter
  voice tests.

## Verification

- Unit tests: endpointer timing, wake grammar match, state transitions,
  barge-in cancellation, clause segmentation.
- Integration: WS test client feeding synthetic PCM (speech-shaped noise and
  cached TTS WAVs) and asserting event order and timing fields.
- Manual: desktop with headphones (barge-in, wake word), desktop with speakers
  (documented threshold behavior), phone over Tailscale, Savage on/off.
