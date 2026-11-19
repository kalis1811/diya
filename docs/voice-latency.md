# Voice latency

Measured on 2026-11-18 with the streaming voice endpoint
`POST /voice/ask/stream`.

Machine: Windows desktop, RTX 3050 (4 GB VRAM), 16 GB RAM. Windows reported
the local LLM (`hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M`, 7.1 GB
in memory) split 60% CPU / 40% GPU. English speech, Piper `en_US-amy-medium`
output, Faster-Whisper `small` CPU INT8 input. The scratch index was empty, so
no personal documents were retrieved (`retrieve_ms` was `0` in every run).

| Run | Model state | Transcribe ms | First audio ms | Total ms |
| --- | --- | --- | --- | --- |
| 1 | cold | 1649 | 16824 | 19396 |
| 2 | cold | 1636 | 15384 | 18475 |
| 3 | cold | 1627 | 16937 | 19418 |
| 4 | warm | 1719 | 4066 | 6418 |
| 5 | warm | 1643 | 2848 | 6895 |
| 6 | warm | 1620 | 5314 | 8283 |

- **Cold** means a freshly started API process with speech models preloaded by
  the startup warm-up, the LLM unloaded from Ollama (`ollama stop`), and the
  answer not yet in the speech cache. The first audio delay is dominated by
  loading the LLM: about 15–17 seconds.
- **Warm** means the same API process with the LLM already resident and the
  same questions asked again, so the synthesized WAV came from the on-disk
  speech cache. First audio arrives in roughly 3–5 seconds.
- `Transcribe ms` is reported by the `transcript` SSE event;
  `First audio ms` and `Total ms` come from the `final` event's `timing`
  object (`time_to_first_audio_ms`, `voice_total_ms`).

For comparison, one run with the startup warm-up disabled took 3290 ms to
transcribe (it loaded Whisper inside the request) and 43731 ms to first audio
on a fully cold machine. The startup warm-up removes the Whisper and Piper
load from the first turn, but it cannot preload the LLM for you.

## Reproducing

Start the API, wait for `/health` to report `"voice": {"tts": "ready",
"stt": "ready"}` and then send a recorded 16 kHz PCM WAV:

```bash
curl -sS -u admin PASSWORD -H "Accept: text/event-stream" \
  -F "file=@question.wav;type=audio/wav" -F "language=en" \
  -F "deep_think=false" -F "history=[]" \
  http://127.0.0.1:8400/voice/ask/stream
```

Read `transcribe_ms` from the `transcript` event and
`time_to_first_audio_ms` / `voice_total_ms` from the `final` event.

## Tamil

Tamil speech output is installed (`ta_IN-rasa_female-medium`) and
`/voice/tts` returns Tamil audio. Tamil speech *input* was not validated:
synthesized Tamil speech sent to `/voice/transcribe` with Faster-Whisper
`small` produced no words, with both `language=ta` and `language=auto`. Treat
English as the demo path for voice input.

## Live voice session (`WS /voice/session`)

The Flutter app and the web client now use a single WebSocket session instead
of one request per utterance. The client mints a single-use token with
`POST /voice/session/token`, opens `/voice/session?token=...`, sends a `hello`
JSON message, then streams raw 16 kHz mono PCM16 little-endian frames. The
server answers with `transcript`, `delta`, and one `audio` WAV per spoken
clause; barge-in (`interrupt` / `interrupted`), `stop`, `listen` and a
`mode` message (`hands_free`, `wake`, `barge_in`) control the turn.

The `final` event's `timing` object reports, for the same machine:

- `endpoint_ms` — detected end of speech to turn start.
- `transcribe_ms` — Whisper time for the recorded utterance.
- `time_to_first_token_ms` — first answer delta after transcription.
- `time_to_first_audio_ms` — first synthesized clause (spoken as soon as its
  sentence boundary is found, not after the whole answer).
- `voice_total_ms` — whole turn.
- `wake_ms` — wake-word detection time, only with "Hey Diya" enabled.

Measured on 2026-11-19 with `scripts/voice_session_probe.py`, same machine and
speech setup as above. The question was synthesized with Piper
("What is the capital of France?") and streamed as 16 kHz mono PCM16 with
2 seconds of trailing silence. The API process was freshly started with the
startup warm-up (LLM preloaded, Whisper and Piper resident); the empty index
again meant nothing was retrieved.

| Run | State | Transcribe ms | First token ms | First audio ms | Total ms |
| --- | --- | --- | --- | --- | --- |
| 1 | first turn | 1889 | 7975 | 8841 | 8842 |
| 2 | warm | 1709 | 4060 | 4947 | 4947 |
| 3 | warm | 1641 | 4008 | 4280 | 4281 |

- `endpoint_ms` was 2660 in every run: the probe always appends the same 2 s
  of silence, and the turn starts once the server's 700 ms silence gate
  closes it.
- The first turn pays most of the LLM load in `time_to_first_token_ms`;
  warm turns answer in about 4 seconds. `voice_total_ms` reflects the first
  spoken clause (the client is already playing audio while the rest of the
  answer streams), so it tracks `time_to_first_audio_ms`.
- `wake_ms` is absent because wake was disabled in these probes. It is only
  reported with "Hey Diya" enabled.

To measure, record a 16 kHz mono PCM16 WAV and run:

```
uv run python scripts\voice_session_probe.py --wav question.wav --password YOUR_PASSWORD
```

Run it once cold and once warm (same question again, LLM resident) and copy
the printed `timing` values here.

Manual checks that the probe cannot cover:

- **"Hey Diya" wake word** (needs the Vosk wake model installed): enable the
  Hey Diya toggle in voice mode, stay silent, say "Hey Diya", then a question.
- **Barge-in**: while Diya is speaking, start talking; playback should stop and
  the transcript should replace the interrupted answer.
- **Hands-free**: enable the toggle and ask two questions back to back; the
  session should re-arm listening after the first answer without another tap.
- **Echo**: the Flutter desktop client has no echo cancellation — use
  headphones for barge-in, otherwise Diya's own voice can trigger it. Browsers
  request `echoCancellation: true` and usually barge-in fine on speakers.

