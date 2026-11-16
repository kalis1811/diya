# Diya voice-first transformation audit and plan

**Audit date:** 2026-11-15

## Technical audit

- **Backend and local intelligence:** `brain/api.py` exposes FastAPI routes.
  `brain/engine.py` uses local Ollama, Qdrant, hybrid dense/BM25 retrieval,
  bounded conversation context, persona rules, and saved memory. MongoDB stores
  conversations when available; local JSON supports memory fallback. SIE is an
  optional local embedding service. No cloud LLM is required for normal chat.
- **Voice already present:** Vosk transcription and Piper synthesis are local,
  lazy-loaded, and exposed through authenticated voice endpoints. Blocking STT,
  TTS, and query operations are offloaded from async routes. The browser client
  already supports continuous microphone capture, RMS-based VAD, silence
  endpointing, segmented speech, and interruption of current playback/request.
  Flutter has tap-to-record transcription, optional auto-send/auto-speak voice
  conversation, and per-answer playback; it does not continuously listen or
  interrupt speech.
- **Language gap:** installed voice files are `vosk-model-small-en-us-0.15` and
  `en_US-amy-medium`. There is no language selector, Tamil speech model, or
  language-specific voice routing. The official Vosk model list has no Tamil
  model. Faster-Whisper supports multilingual recognition and offers CPU INT8;
  its CUDA path has additional CUDA/cuDNN requirements, so CPU is the safer first
  target on this laptop's RTX 3050 4 GB GPU.
- **Wake word/VAD gap:** no wake-word detector or local audio-device manager is
  installed. Browser VAD is a custom RMS energy threshold, not Silero VAD.
  openWakeWord currently documents English-only pretrained support; Tamil wake
  phrase accuracy needs separate training and evaluation.
- **Speech response gap:** Piper currently selects the first compatible voice
  asset with the configured Amy English voice preference. There is no Tamil
  voice selection or voice metadata exposed to clients. Community Tamil Piper
  artifacts exist, but quality, license, and packaging compatibility need
  review before adopting one.
- **Search gap:** explicit Google search commands currently open Google results
  in a browser; Diya does not fetch pages, summarize retrieved results, or cite
  sources for those commands. Current-news questions use the optional
  NewsAPI.org integration. Google's Custom Search JSON API is closed to new
  customers and scheduled to end on 2027-01-01; a new search feature should use
  a provider adapter and fail clearly when no provider is configured.
- **Automation and safety:** browser actions are allow-listed. The caretaker
  ledger tracks task state but does not execute arbitrary shell commands.
  Existing approval and review boundaries should remain in place.
- **Tests and configuration:** Python tests cover API contracts, voice helpers,
  engine, storage, and action parsing; Node tests cover browser VAD/WAV capture
  and request cancellation. These do not establish physical-device latency,
  Tamil recognition quality, wake-word false-accept rate, or voice quality.
  Python settings are environment based; voice assets are local and ignored.
  Flutter has separate widgets/controllers and an HTTP API client.
- **Workspace state:** the checkout contains extensive pre-existing modified
  and untracked files. Keep those changes intact and make small, isolated
  additions. No feature work should replace the current architecture.

## Implementation plan

1. **Stabilize voice contracts and diagnostics.** Keep existing endpoints
   compatible; add explicit language/provider metadata, cancellation behavior,
   configuration validation, and model readiness reporting. Add fake-backed
   tests before changing runtime paths.
2. **Add multilingual local STT.** Introduce a provider interface. Preserve
   Vosk as the lightweight English path and add optional Faster-Whisper for
   English/Tamil on CPU INT8 with locally cached model files. Support explicit
   language choice and auto-detection; report missing model assets clearly.
3. **Add Tamil TTS selection.** Preserve Piper English output. Evaluate local
   Tamil voice candidates for licensing, naturalness, latency, and offline
   startup. Add the selected voice only behind a provider/config boundary.
4. **Unify voice conversation state.** Preserve the browser's working continuous
   mode and add matching state/cancellation contracts to Flutter. Track
   listening, endpointing, transcription, thinking, speaking, and failure.
5. **Improve VAD and barge-in.** Measure the current RMS detector first; add
   Silero VAD only if it improves endpoint quality enough to justify runtime and
   model cost. Keep interruption responsive and audio queues bounded.
6. **Add wake-word activation.** Implement configurable English “Hey Diya” on
   the laptop voice client with an explicit enable/disable and microphone state.
   Treat Tamil wake-word support as a separately evaluated custom-model task;
   never claim it works based on English models.
7. **Add optional, cited web search.** Build a provider-neutral search adapter
   that runs only on explicit requests, extracts bounded page text, passes
   sources to local Ollama, and returns clickable citations. Do not depend on
   Google's discontinued-to-new-customers API; support an existing Google key
   only as a temporary provider if the user already has access.
8. **Integrate safe desktop actions.** Route spoken commands through the
   existing allow-list/tool boundary. Require explicit confirmation for
   destructive or security-sensitive actions; reject arbitrary shell text.
9. **Make the clients voice-first.** Add prominent mic control, live state and
   visualizer, language selection, voice settings, online/offline indicator,
   search sources, transcript, and accessible text fallback while retaining the
   existing theme and conversation controls.
10. **Verify and document.** Add offline unit/API tests and bounded integration
    checks for languages, interruptions, wake-word false triggers, search
    failures, and confirmation gates. Document downloads, model licenses,
    storage, setup, and known hardware limits; distinguish tested features from
    optional assets not installed on a fresh checkout.

## Upstream references checked

- [Faster-Whisper project](https://github.com/SYSTRAN/faster-whisper)
- [openWakeWord project and language support](https://github.com/dscripka/openWakeWord)
- [Vosk available models](https://alphacephei.com/vosk/models.html)
- [Google Custom Search JSON API status](https://developers.google.com/custom-search/v1/overview)
- [Community Tamil Piper voice artifact (candidate only)](https://huggingface.co/datasets/Jeyaram-K/piper-tamil-voice)

## Progress after the audit

- Added optional local Faster-Whisper English/Tamil recognition, language
  selection, model setup, and readiness reporting. Vosk remains the default
  until Faster-Whisper is installed and selected.
- Added optional Tamil Piper voice selection and a downloader for the
  CC-BY-4.0 AI4Bharat Rasa voice, with attribution guidance. The Tamil model is
  not bundled or downloaded automatically.
- Carried the detected speech language into streamed browser replies and
  Flutter playback. Existing microphone permission, RMS endpointing, streaming,
  and playback cancellation remain in use.
- Added phone connection diagnostics and a Private-network-only Windows
  Firewall recipe to the live-test guide.
- Validated provider behavior with 40 focused Python tests, Python compile
  checks, JavaScript syntax checking, and targeted Dart analysis.

Still to implement or validate: a laptop wake-word service, measured wake-word
and Tamil quality, optional search retrieval with citations, a consistent
hands-free state machine on Flutter, and physical-device integration testing.
The optional dependency lock update could not complete because package-index
DNS/network access was unavailable in the build environment.
