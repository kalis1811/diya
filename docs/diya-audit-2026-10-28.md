# DIYA voice and caretaker audit — 2026-10-28

## User-provided release history

The user reports that the previous Windows app update was completed on
2026-10-26 at 14:25 UTC. That update routed “what changed/updated?” questions
to the software activity log, made empty Ollama responses show an actionable
retry error, and rebuilt the Windows app. This is release history supplied by
the user; the current source behavior and tests are audited separately below.

## Confirmed architecture

- `brain/api.py` is the FastAPI entry point. The browser UI is served from
  `brain/static`; a Flutter client is also present. `run_diya.bat` launches the
  API with `uv run python -m brain.api`.
- `brain/engine.py` performs local retrieval and streams Ollama text through
  `brain/ollama_client.py` (`POST /api/chat`, streaming enabled). The selected
  model comes from `BRAIN_LLM_MODEL`; the checked-in example names a Nemotron
  model. The client supports token limits and optional GPU-layer settings, but
  the app does not inspect the model's effective context length or loaded GPU
  layers.
- Voice input is an uploaded WAV processed by Vosk in `brain/vosk_stt.py`; voice
  output is a WAV synthesized by a Piper subprocess in `brain/piper.py`.
  `/voice/ask` remains a complete-answer endpoint. The browser's Voice toggle
  calls `/query/voice/stream` for deltas and sentence-sized WAV segments. Its
  Speak button now captures microphone audio in the browser, applies configurable
  RMS VAD and silence endpointing, then posts one 16 kHz mono PCM WAV to
  `/voice/ask/stream` for transcription and streaming response.
- The browser retains microphone access until the user stops listening. Speech
  sustained beyond the configured minimum cancels current playback/request;
  speech playback is one segment at a time. Echo cancellation is requested from
  the browser, but actual acoustic echo behavior and microphone stability were
  not verified on a physical device. The backend does not open an audio device.
- Sequential Thinking starts an MCP server on selected request paths; the
  backend does not expose a persistent MCP connection whose status can be
  checked.
- Gmail access is read/search plus draft creation; Calendar access is
  read-only. WhatsApp support creates a review-and-send handoff link. The
  repository explicitly does not send email or WhatsApp messages. These
  controls must remain in place.
- Common calendar questions now have a deterministic chat path for today,
  tomorrow, and this week (including a short “what about tomorrow?” follow-up
  after a calendar question). It calls the existing read-only Calendar method,
  gives a concise event summary, and reports access failures without inventing
  events. Explicit email-draft requests also use the local model and existing
  Gmail draft API, but do not send mail.
- Model context uses up to eight prior user/assistant messages, each clipped to
  2,000 characters. MongoDB is authoritative when connected; with MongoDB
  unavailable, the browser sends this bounded context from its local chat. The
  memory store has a local file fallback. The model does not directly execute
  arbitrary shell commands.

## Confirmed defects and limits

- Async `/voice/transcribe` and `/voice/ask` previously ran Vosk, the query, and
  Piper directly on the event loop. They now offload those blocking calls to
  Starlette's worker thread pool. This keeps other async requests schedulable;
  it does not make synthesis itself faster.
- Live invocation exposed two Vosk integration defects missed by the fakes:
  the recognizer method is `AcceptWaveform` (capital W, lowercase f), and
  `FinalResult()` returns JSON text rather than a Python dictionary. Both are
  fixed; malformed final JSON now becomes a `VoskError`.
- Voice output begins after the first complete sentence or safe phrase boundary
  arrives. A bounded two-segment speech queue and four-event delivery queue
  allow Ollama generation and one sequential Piper worker to run concurrently.
  The browser waits for each audio segment before reading ahead, so playback
  does not overlap and network backpressure limits buffering. Piper's current
  subprocess API cannot stop an already-running synthesis process; cancellation
  stops playback and prevents queued segments from starting.
- Browser VAD uses a fixed-size ScriptProcessor callback and RMS threshold, not
  a speech-trained classifier. No physical-device false-positive, recognition,
  acoustic echo, or full conversation-turn test was available. Piper synthesis
  already in progress cannot be stopped at the subprocess layer; the browser
  stops playback and the bounded queue prevents later segments from playing.
- The Vosk and Piper engines are initialized by local asset discovery. The
  installed project dependencies include Vosk; Piper is a bundled executable
  and ONNX voice asset rather than a Python package. Both speech engines are
  CPU-oriented in this code path; actual per-process GPU allocation was not
  measured.
- Piper pacing is configurable through validated `BRAIN_PIPER_LENGTH_SCALE`
  and `BRAIN_PIPER_SENTENCE_SILENCE` settings. These control rate and pauses;
  they do not establish subjective voice quality. Synthesis also has a
  validated 5–300 second subprocess timeout (60 seconds by default), so a hung
  Piper process is killed and reported as a recoverable `PiperError`.
- Piper output is now checked for a readable, nonempty, complete WAV before it
  is returned to the API. The temporary output is still removed on both success
  and failure, and malformed-output coverage verifies cleanup.
- At the initial audit snapshot, Ollama was not running, so live generation and
  model/speech VRAM contention could not be measured then. A later temporary
  service run supplied the live measurements in Verification below.
- The host reported an RTX 3050 Laptop GPU with 4,096 MiB total and 716 MiB in
  use at inspection time. This is a host snapshot, not evidence of which
  process owned the allocated memory.
- The initial offline audit had no running Ollama service, so real voice output
  could not be assessed then. A later synthetic end-to-end check generated and
  returned speech audio but was not listened to.
- API tests initially stalled when local socket access was restricted. Running
  them with reviewed local-socket access resolved that environment limitation.
  The initial default pytest temp path also failed; repository-local basetemp
  paths worked.

## Changes in this audit

- Fixed an existing browser-action success-path indentation defect discovered
  during the user's live YouTube check. The approved site was being opened, but
  the “Opened YouTube” result was unreachable after a successful opener call;
  the chat then fell through and gave a misleading model response. The
  allow-listed explicit command parser now also accepts “launch the YouTube
  app/website” and browser-qualified Google/YouTube requests, mapping them to
  the public website in the default browser. It does not launch arbitrary
  native applications. Added persona guidance and parser/engine/API regressions.
- Added an allow-listed shopping handoff for explicit item requests on
  Amazon.in, Blinkit, and Flipkart (also accepts the common “Flipcart” spelling).
  The command opens that marketplace's product search page and says clearly
  that no order was placed. The owner must select the exact variant, review
  availability, price, delivery address and total, and confirm checkout on the
  marketplace. No direct consumer checkout API is used; public Amazon Creator
  and Flipkart Affiliate APIs are product discovery/referral interfaces, not
  consumer order-submission APIs.
- Added a read-only, admin-protected `GET /diagnostics` endpoint. It reports
  Ollama reachability and configured-model presence, voice initialization,
  dependency availability, recent operational failures, and explicit notes
  where this application cannot inspect devices, persistent MCP client state,
  or test results. It does not start models or execute shell commands.
- Added an explicit browser audio check in the Admin panel. On user request it
  asks for microphone permission, samples a short RMS window locally, plays a
  quiet tone, then stops the microphone tracks and closes the audio context.
  Audio is not uploaded or saved. The UI asks the user to confirm audibility;
  the browser can report tone scheduling but cannot verify physical speaker
  output. The check is blocked while normal voice capture or playback is active.
- Moved blocking Vosk, query, and Piper work in the two async voice routes to
  the thread pool.
- Added `POST /query/voice/stream` and sentence-safe speech cleanup for common
  Markdown, fenced code, URLs, and JSON payloads. The browser displays streamed
  text while it plays audio segments in order; a new turn aborts the old fetch
  and pauses any active segment. When browser autoplay is blocked, audio
  controls are attached to the message.
- Added per-request streaming timings: the engine reports time to first streamed
  model token, the voice endpoint reports time to first synthesized audio in its
  final SSE timing object, and the browser records
  `diya.voice.time-to-first-playback` in the Performance timeline when the audio
  element begins playback. Browser playback start is a proxy for audible output;
  it does not measure sound at the physical speaker.
- Added browser microphone capture, bounded utterance buffering, configurable
  VAD/silence/minimum-speech settings, interruption on confirmed speech, and
  `POST /voice/ask/stream` for local Vosk transcription followed by the same
  streamed answer/audio events. Audio is submitted once per endpointed utterance;
  the server rejects empty and over-10-MB recordings.
- Added validated Piper rate and sentence-pause settings and passed them to the
  existing local Piper CLI, preserving the current voice and default pacing.
- Fixed the Vosk binding call and parsed its JSON results. The recognizer now
  retains finalized segments across pauses and requests word-level confidence;
  unit fakes now mirror Vosk's actual string-returning API. Recognizer runtime
  failures are converted to a typed `VoskError`, so the voice endpoint can
  return a transcription error instead of an unhandled server failure.
- On stream cancellation, the server now saves the user question and partial
  assistant text so follow-up requests can use the interrupted turn. It avoids
  replacing shortcut answers identified by new storage message IDs before
  their stream began. Repeated identical questions remain distinct turns;
  failed persistence records only the error type, not message content.
- Browser cancellation also saves the visible partial response to local storage
  when MongoDB is unavailable. A request-generation guard aborts prior fetches
  and prevents their completion handlers from overwriting newer turns.
- MongoDB model-context and voice-turn checks now query only the latest needed
  messages. The existing UI conversation endpoint continues to load full history
  for display, while model context remains bounded to eight messages. When
  MongoDB is offline, typed and voice requests send up to eight prior user or
  assistant messages from browser state; the API validates roles and caps each
  message at 2,000 characters and the encoded voice payload at 32 KiB. Stored
  MongoDB history takes precedence over client-supplied context when available.
  A regression test verifies that short follow-up questions use the prior user
  question both to guide retrieval and as model conversation context.
- Restored the deterministic schedule's explicit grocery item when the user
  mentions it, leaving its duration unscheduled. Added a clear retry response
  for an empty non-thinking model result, aligned the brief identity response
  with its existing tests, and report malformed DOCX archives before the reader
  silently skips them.
- Added mocked Gmail and Calendar regression checks, including an assertion
  that composing an email uses Gmail's draft endpoint and never sends it. Added
  a WhatsApp handoff-link test confirming the API returns a reviewable URL and
  does not send a message. Google OAuth, Gmail, and Calendar transport or
  malformed-response failures are normalized to actionable integration errors;
  corrupt saved tokens and malformed refresh responses ask the user to reconnect,
  and malformed Calendar events are rejected rather than silently summarized.
- Connected clear chat and voice calendar questions to the existing read-only
  Calendar service. The response filters results to the requested local date
  range, speaks start time, title, and location only, and says when it cannot
  access the calendar. Added tests for intent detection, history-based date
  follow-ups, date filtering, concise summaries, access failures, and network
  transport error conversion.
- Added chat and voice email drafting for explicit write/draft requests. Diya
  asks for a recipient email address when missing, uses the local Ollama model
  to produce a bounded JSON subject/body, and saves only through Gmail's draft
  endpoint. Send requests are refused, including “send it” after a draft. An
  identical retry reuses the previous successful answer to avoid creating a
  second draft. The result is reported as saved only when Gmail returns a draft
  ID. Tests cover recipient clarification, local-model failures, disconnected
  Gmail, JSON validation, retry behavior, and the no-send boundary.
- Added unit coverage for diagnostic success/failure reporting and API-level
  coverage for route authorization and voice worker-thread dispatch. The API
  suite later passed when local socket access was available.

## Verification

- Python: 3.12.13. Installed versions include FastAPI 0.144.0, httpx 0.28.1,
  Vosk 0.3.45, NumPy 2.5.4, pytest 9.1.1, and Pydantic 2.14.1.
- Node: 9 tests passed across the audio diagnostics, VAD/WAV, and request-guard
  suites (local signal measurement, silent/denied microphone, resource cleanup,
  noise rejection, interruption and silence endpointing, bounded buffers, WAV
  resampling, stale-turn invalidation, and abort behavior). `node --check`
  passed for `audio_diagnostics.js` and `app.js`.
- Latest focused Vosk/Piper run: 21 passed, including recognizer runtime error
  normalization and malformed Piper WAV rejection with temporary-file cleanup.
- Engine stream tests assert that a nonnegative time-to-first-token value is
  emitted. A later local model run measured live model and voice-stream timings
  below; browser playback timing remains a browser-side metric, and physical
  speaker output was not measured.
- Current focused Python run: 12 passed across voice-stream helpers and
  bounded conversation history/storage; the ASGI streaming route test was
  deselected because async execution stalls in this Windows sandbox at the
  socket-pair/event-loop boundary. Python compileall also passed.
- Full local/offline plus API suite: 182 passed, 1 deselected in 13.76 seconds.
  The only deselection was the OCR backend initializer, which constructs
  PaddleOCR and can initialize model weights. `tests/test_live.py` was excluded
  because it requires a populated knowledge index; `data/raw` is empty in this
  checkout. Five live-model tests had previously skipped while Ollama was
  unavailable.
- Earlier broad runs exposed the schedule, identity, malformed-DOCX warning,
  and empty-answer mismatches now fixed above. The current wider offline run
  passes those tests.
- Baseline note: the default pytest temp location originally produced 125
  setup errors and 5 skips before tests ran. Using a repository-local basetemp
  and reviewed local-socket access allowed the current 182-test run to complete.
- A local Piper sample took 2,843 ms to synthesize a 2.87-second, 22,050 Hz
  mono WAV (126,624 bytes). Three separate short utterances took 1,565 ms in
  total. These are local synthesis measurements, not end-to-end or before/after
  comparisons. They predate the live voice-stream measurement below; none of
  the generated audio samples were perceptually evaluated.
- With the newly configurable CLI rate, a single fixed phrase synthesized at
  `length_scale=1.0` in 587 ms to 4.52 seconds of 22,050 Hz WAV (199,444 bytes);
  at `0.85` it took 597 ms to 4.22 seconds (186,132 bytes). This one-run
  comparison shows the CLI setting changes output duration, not a reliable
  latency improvement; the samples were not listened to.
- A repeated local Piper-to-Vosk check for “I have an appointment at three PM
  tomorrow” produced “i have an appointment at three pm tomorrow” (case and
  final punctuation differ). Piper took 523 ms and emitted a 145,568-byte WAV;
  Vosk took 1,372 ms on the first call and 735 ms on the warmed call, reporting
  confidence 1.000 after word-level results were enabled. This uses synthetic
  speech and is not a real-microphone accuracy measurement or benchmark.
- Fresh repeat on 2026-10-28 confirmed both local engines still initialize.
  Piper synthesized the same phrase in 595 ms to a 140,448-byte WAV; Vosk
  transcribed it in 1,324 ms as “i have an appointment at three pm tomorrow”
  with confidence 1.000. This is one run, not a before/after benchmark, and the
  WAV was not listened to.
- A further local run measured 3.219 seconds of synthetic WAV transcribed in
  1.393 seconds (real-time factor 0.433), with the same transcript. Vosk is
  installed; neither `faster-whisper` nor OpenAI Whisper is installed. This
  small synthetic sample supports retaining Vosk for now, but does not establish
  real-microphone accuracy or rule out a faster alternative on varied speech.
- At the initial diagnostic snapshot Ollama was unavailable (`ConnectError`)
  while Vosk and Piper were ready. The RTX 3050 Laptop GPU has 4,096 MiB total;
  `nvidia-smi` figures are host-wide snapshots, not per-process allocations.
- A direct application-factory probe with a stub retrieval engine returned
  `/health` status `ok`, discovered both local voice engines, and reported
  MongoDB's `ServerSelectionTimeoutError` with local-memory fallback. A later
  isolated HTTP launch of the actual entry point served `/health` with status
  `needs_ingest`, both voice engines ready, and the same local-memory fallback.
- Follow-up on 2026-10-28: re-ran the offline suite from the repository's
  `.venv` with API/live suites excluded and the two known hanging/heavy cases
  deselected; result was 163 passed, 2 deselected in 7.49 seconds. The
  ASGITransport voice-stream route test was also attempted by itself and
  stalled without local socket access. With reviewed local-socket access, the
  full API suite passed (18 passed in 6.87 seconds), then the combined suite
  passed (182 passed, 1 deselected). The actual module entry point also served
  `/health` on an isolated port and data directory. `uv run python -m brain.api`
  itself could not query its user-level interpreter cache in the sandbox, so
  this runtime check used the repository `.venv` interpreter.
- Follow-up: the Flutter launcher and PATH-resolved Dart commands remained
  active without output in this sandbox. Using the SDK executable directly at
  `C:\flutter_windows_3.38.7-stable\flutter\bin\cache\dart-sdk\bin\dart.exe`
  reported Dart 3.13.5 and completed `dart analyze` in
  `flutter_frontend` with “No issues found!”. The Flutter CLI itself was not
  verified.
- The API suite exposed an Ollama outage message mismatch. Changed the affected
  503 responses from “Inference service” to “Ollama inference service”; all 18
  API tests pass after this correction.
- Follow-up on 2026-10-28: focused browser-command parser/engine suite passed
  (9 passed), and the authenticated API command route test passed (1 passed).
  A later full-suite rerun stalled while the user's running SIE service was
  returning repeated 503s; this run is not counted as a passing full suite.
- Ollama inventory found the configured Nemotron model installed (about 6.18 GB
  in the `/api/tags` result; `ollama ps` showed about 7.1 GB loaded size, 4096
  context, and 68% CPU / 32% GPU offload). A cold short prompt reached its
  first text token in 46.5 seconds (22.0 s model load and 24.2 s prompt
  evaluation); peak host GPU memory was 3,205 MiB of 4,096 MiB, with a 100%
  sampled utilization peak. A repeat with file cache warm returned “ready” in
  15.6 seconds, with 14.5 s load, 0.74 s prompt evaluation, and 3,174 MiB peak
  host GPU memory. These are single short-prompt measurements, not a stable
  benchmark; process-level VRAM ownership was not available from the WDDM
  `nvidia-smi` snapshot.
- A synthetic end-to-end `/voice/ask/stream` API check used actual local Piper,
  Vosk, and the loaded Nemotron model (with retrieval stubbed because there is
  no populated index/SIE backend in this checkout). Piper generated a 90,784
  byte input WAV; Vosk transcribed “say only the word ready” with confidence
  1.0; Nemotron answered “ready”; and the API emitted transcript, delta, audio,
  and final events with a 32,928 byte audio segment. For this warm-model run,
  server timing was 935 ms to first text and 1,629 ms to first synthesized
  audio after transcription; the client received the first audio after 3,004 ms
  from request start and the request completed in 3,013 ms. Peak host GPU memory
  was 3,206 MiB. The generated audio was not acoustically evaluated.

## Remaining work

Run the Admin audio check and verify the mic and barge-in flow on actual
browser/audio devices. Populate the knowledge index and make the configured
SIE embedding service reachable (the Docker daemon pipe was inaccessible in
this sandbox) to test the production retrieval path. Then measure first
token and first audio under repeated requests, false interruptions,
end-of-utterance behavior, and GPU/RAM use. Current timing data covers only
short synthetic prompts and a warm-model voice request.
