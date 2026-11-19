# Competition Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Diya demo-ready for an online voice-AI competition: first speech plays while the answer is still streaming, cold-start cost is removed, and the UI is verified against the Sanctuary of Thought design with no clipping or fake data.

**Architecture:** Reuse the backend voice contract the web client already exercises. `/voice/ask/stream` transcribes once, then streams `transcript`, `delta`, `audio` (sentence-sized WAV), and `final` events. Flutter consumes this stream, renders the transcript/answer like text chat, and feeds audio segments into a serial playback queue; interrupting cancels the stream and drains the queue. The backend preloads STT models at startup, reports timing fields, and caches synthesized WAV by text/settings.

**Tech Stack:** Python 3.12 / FastAPI / Starlette threadpool / Vosk / Faster-Whisper / Piper; Flutter 3.x / `http` package / `audioplayers` / `record`; tests: pytest, `flutter test`.

**Spec:** `docs/superpowers/specs/2026-11-18-competition-polish-design.md`

## Global Constraints

- Do **not** run `git commit` or any other write to git history until the owner explicitly authorizes it. Commit steps below are prepared for that point; leave them unchecked until told.
- Never fake demo data. Mockup placeholders (VRAM numbers, dispatch feed, sample documents, cluster map) are omitted.
- UI colors, radii, and spacing come only from `flutter_frontend/lib/src/theme/diya_tokens.dart`. Fonts Manrope and JetBrainsMono are already bundled.
- All Python tests must run offline. Use fakes; never call the real Ollama, Vosk model, or Piper binary in unit tests.
- Preserve current behavior for `/voice/tts`, `/voice/transcribe`, `/voice/ask`, and the web client. Additive changes only, except the refactor described in Task 2.
- Windows shell is Git Bash. Flutter commands run inside `flutter_frontend/`.
- Live UI verification requires the owner to sign in once; the app has no automated login.

---

### Task 1: Preload speech models at startup

**Files:**
- Create: `brain/voice_warmup.py`
- Modify: `brain/vosk_stt.py` (add `warm_up`)
- Modify: `brain/faster_whisper_stt.py` (add `warm_up`)
- Modify: `brain/piper.py` (add `warm_up`)
- Modify: `brain/config.py` (add `voice_warmup` setting)
- Modify: `brain/api.py:947-955` (call warm-up in lifespan)
- Modify: `.env.example`
- Test: `tests/test_voice_warmup.py`

**Interfaces:**
- Produces: `warm_voice_engines(stt=None, tts=None) -> dict[str, str]`
- Produces: `VoskEngine.warm_up() -> None`, `FasterWhisperEngine.warm_up() -> None`, `PiperEngine.warm_up() -> None`
- Consumes: existing `stt`, `tts` objects built in `create_app` (`brain/api.py:548-552`)

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_voice_warmup.py
from brain.voice_warmup import warm_voice_engines


class RecordingWarmUp:
    def __init__(self):
        self.calls = 0

    def warm_up(self):
        self.calls += 1


class ExplodingWarmUp:
    def warm_up(self):
        raise RuntimeError("model file is corrupt")


class NoWarmUp:
    pass


def test_warm_up_calls_both_engines():
    stt, tts = RecordingWarmUp(), RecordingWarmUp()
    report = warm_voice_engines(stt=stt, tts=tts)
    assert report == {"stt": "ready", "tts": "ready"}
    assert stt.calls == 1 and tts.calls == 1


def test_warm_up_failure_is_reported_and_not_raised():
    report = warm_voice_engines(stt=ExplodingWarmUp(), tts=NoWarmUp())
    assert report["stt"].startswith("failed: RuntimeError")
    assert report["tts"] == "no warm_up"


def test_warm_up_skips_absent_engines():
    assert warm_voice_engines() == {}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run python -m pytest tests/test_voice_warmup.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'brain.voice_warmup'`

- [ ] **Step 3: Create the warm-up module**

```python
# brain/voice_warmup.py
"""Preload local speech models so the first demo turn is not the slowest."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def warm_voice_engines(stt=None, tts=None) -> dict[str, str]:
    """Load each engine's model once. Failures are reported, never raised."""
    report: dict[str, str] = {}
    for name, engine in (("stt", stt), ("tts", tts)):
        if engine is None:
            continue
        warm = getattr(engine, "warm_up", None)
        if warm is None:
            report[name] = "no warm_up"
            continue
        try:
            warm()
            report[name] = "ready"
        except Exception as exc:
            report[name] = f"failed: {type(exc).__name__}: {exc}"
            logger.warning("%s warm-up failed: %s", name.upper(), report[name])
    return report
```

- [ ] **Step 4: Add `warm_up` to the engines**

In `brain/vosk_stt.py`, after `_make_recognizer`:

```python
    def warm_up(self) -> None:
        """Load the Kaldi model into memory before the first request."""
        self._make_recognizer(16000)
```

In `brain/faster_whisper_stt.py`, after `_load_model`:

```python
    def warm_up(self) -> None:
        """Load the CTranslate2 model before the first request."""
        self._load_model()
```

In `brain/piper.py`, after `synthesize`:

```python
    def warm_up(self) -> None:
        """Prime the Piper binary and voice file in the OS file cache.

        Piper loads its voice per process, so this does not keep state in
        memory; it removes cold disk reads from the first demo segment.
        """
        self.synthesize("Diya is ready.")
```

- [ ] **Step 5: Add the setting**

In `brain/config.py` `_DEFAULTS`, after `BRAIN_PIPER_TIMEOUT_SECONDS`:

```python
    "BRAIN_VOICE_WARMUP": "on",
    "BRAIN_TTS_CACHE_ENTRIES": "64",
```

In the `Settings` dataclass near the voice fields:

```python
    voice_warmup: bool = True
    tts_cache_entries: int = int(_DEFAULTS["BRAIN_TTS_CACHE_ENTRIES"])
```

In `get_settings()` where the dataclass is constructed:

```python
        voice_warmup=os.environ.get(
            "BRAIN_VOICE_WARMUP", _DEFAULTS["BRAIN_VOICE_WARMUP"]
        ).casefold() not in {"off", "0", "false", "no"},
        tts_cache_entries=int(os.environ.get(
            "BRAIN_TTS_CACHE_ENTRIES", _DEFAULTS["BRAIN_TTS_CACHE_ENTRIES"])),
```

In `Settings.__post_init__` add:

```python
        if self.tts_cache_entries < 0:
            raise ValueError("tts_cache_entries must be zero or greater")
```

In `.env.example`, after the Piper block:

```
# Preload STT models and prime Piper at startup (on/off).
BRAIN_VOICE_WARMUP=on
# Bounded on-disk cache for synthesized WAV segments; 0 disables it.
BRAIN_TTS_CACHE_ENTRIES=64
```

- [ ] **Step 6: Call warm-up from the lifespan**

In `brain/api.py`, replace the lifespan body (`brain/api.py:947-955`) with:

```python
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        software_log.record_configuration_changes(settings)
        embedding_service = "Superlinked SIE" if settings.embed_backend == "sie" else "Ollama"
        software_log.record(
            settings, "runtime",
            f"Diya API started. Chat model: {settings.llm_model}; embeddings: "
            f"{settings.embed_model} through {embedding_service}.")
        if settings.voice_warmup:
            from brain.voice_warmup import warm_voice_engines
            report = await run_in_threadpool(warm_voice_engines, stt, tts)
            software_log.record(settings, "runtime", f"Voice warm-up: {report}")
        yield
```

- [ ] **Step 7: Run the tests**

Run: `uv run python -m pytest tests/test_voice_warmup.py tests/test_config.py tests/test_voice_piper.py tests/test_voice_vosk.py tests/test_faster_whisper_stt.py -q`
Expected: PASS

- [ ] **Step 8: Commit (only after owner authorization)**

```bash
git add brain/voice_warmup.py brain/vosk_stt.py brain/faster_whisper_stt.py brain/piper.py brain/config.py brain/api.py .env.example tests/test_voice_warmup.py
git commit -m "feat(voice): preload speech models at startup"
```

---

### Task 2: Report transcription and total voice timings

**Files:**
- Modify: `brain/api.py:1976-2021` (`/voice/ask/stream`)
- Modify: `brain/api.py:2218-2359` (extract `_voice_stream_response`)
- Test: `tests/test_voice_stream.py`

**Interfaces:**
- Produces: transcript event field `transcribe_ms: int`
- Produces: final timing fields `voice_total_ms: int` (alongside existing `time_to_first_audio_ms`)
- Consumes: `normalize_language`, `_transcribe_audio`, `query_stream`, `SpeechSegmenter`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_voice_stream.py` (it already imports `asyncio`,
`base64`, `json`, `httpx`, `create_app`, and `Settings`):

```python
def test_voice_ask_stream_reports_transcription_and_total_timings():
    from types import SimpleNamespace

    class FakeStt:
        def transcribe(self, _audio):
            return SimpleNamespace(text="Read my notes.", confidence=0.9, language="en")

    class FakeTts:
        def synthesize(self, text):
            return ("WAV:" + text).encode()

    class FakeEngine:
        def query_stream(self, *_args, **_kwargs):
            yield {"type": "delta", "text": "Here is the note. "}
            yield {"type": "delta", "text": "It is short."}
            yield {"type": "final", "sources": [], "timing": {}}

    settings = Settings(admin_username="admin", admin_password="test-password",
                        voice_warmup=False)
    app = create_app(engine=FakeEngine(), settings=settings,
                     tts=FakeTts(), stt=FakeStt())
    token = base64.b64encode(b"admin:test-password").decode()

    async def request():
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test",
                headers={"Authorization": f"Basic {token}"}) as client:
            return await client.post("/voice/ask/stream",
                                     files={"file": ("u.wav", b"wav")})

    response = asyncio.run(request())
    events = [json.loads(line[6:]) for line in response.text.splitlines()
              if line.startswith("data: ")]
    transcript = next(event for event in events if event["type"] == "transcript")
    final = next(event for event in events if event["type"] == "final")
    assert isinstance(transcript["transcribe_ms"], int)
    assert transcript["transcribe_ms"] >= 0
    assert isinstance(final["timing"]["voice_total_ms"], int)
    assert final["timing"]["voice_total_ms"] >= transcript["transcribe_ms"]
    assert final["timing"]["time_to_first_audio_ms"] is not None
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run python -m pytest tests/test_voice_stream.py::test_voice_ask_stream_reports_transcription_and_total_timings -q`
Expected: FAIL with `KeyError: 'transcribe_ms'`

- [ ] **Step 3: Extract the reusable stream builder**

In `brain/api.py`, remove the `@app.post("/query/voice/stream")` decorator from
line 2218 and rename the function to:

```python
    async def _voice_stream_response(req: QueryRequest,
                                     speech_language: str | None = None,
                                     started_at: float | None = None):
```

Immediately after the function body (after the closing `return StreamingResponse(...)`
of `query_voice_stream`, around line 2359), add the endpoint wrapper:

```python
    @app.post("/query/voice/stream")
    async def query_voice_stream(req: QueryRequest,
                                 speech_language: str | None = None):
        return await _voice_stream_response(req, speech_language)
```

Replace lines 2302-2303 (the `event.setdefault("timing", {})["time_to_first_audio_ms"] = first_audio_ms`
statement) with:

```python
                                timing = event.setdefault("timing", {})
                                timing["time_to_first_audio_ms"] = first_audio_ms
                                if started_at is not None:
                                    timing["voice_total_ms"] = round(
                                        (time.perf_counter() - started_at) * 1000)
```

- [ ] **Step 4: Update `/voice/ask/stream`**

At the top of the route (`brain/api.py:1982`), before reading the file:

```python
        utterance_started_at = time.perf_counter()
```

Around the transcription call:

```python
        transcribe_started_at = time.perf_counter()
        transcript = await _transcribe_audio(stt, audio, language)
        transcribe_ms = round((time.perf_counter() - transcribe_started_at) * 1000)
```

Replace the `query_voice_stream(...)` call with:

```python
        response = await _voice_stream_response(
            req,
            speech_language=normalize_language(language)
            or getattr(transcript, "language", None),
            started_at=utterance_started_at,
        )
```

Replace the transcript event payload with:

```python
            yield (f"data: {json.dumps({'type': 'transcript', 'text': transcript.text, 'confidence': transcript.confidence, 'language': getattr(transcript, 'language', None), 'transcribe_ms': transcribe_ms}, ensure_ascii=False)}\n\n")
```

- [ ] **Step 5: Run the voice tests**

Run: `uv run python -m pytest tests/test_voice_stream.py tests/test_api.py -q`
Expected: PASS (existing `/query/voice/stream` behavior unchanged)

- [ ] **Step 6: Commit (only after owner authorization)**

```bash
git add brain/api.py tests/test_voice_stream.py
git commit -m "feat(voice): report transcription and total turn timings"
```

---

### Task 3: Cache synthesized speech on disk

**Files:**
- Create: `brain/tts_cache.py`
- Modify: `brain/voice.py:29-39` (`resolve_tts`)
- Test: `tests/test_tts_cache.py`

**Interfaces:**
- Produces: `CachedSpeech(engine, directory: Path, *, max_entries: int, signature: str)`
- Produces: `.synthesize(text, language=None) -> bytes`, plus proxied engine attributes through `__getattr__`
- Consumes: `PiperEngine.discover(settings)` and `Settings.tts_cache_entries` from Task 1

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_tts_cache.py
from pathlib import Path

from brain.tts_cache import CachedSpeech


class CountingTts:
    def __init__(self):
        self.calls = []

    def synthesize(self, text, language=None):
        self.calls.append((text, language))
        return f"WAV:{language}:{text}".encode()


def test_cache_miss_then_hit_skips_engine(tmp_path: Path):
    engine = CountingTts()
    cache = CachedSpeech(engine, tmp_path, max_entries=4, signature="voice-a")
    first = cache.synthesize("Hello.", "en")
    second = cache.synthesize("Hello.", "en")
    assert first == second == b"WAV:en:Hello."
    assert engine.calls == [("Hello.", "en")]


def test_cache_key_includes_language_and_signature(tmp_path: Path):
    engine = CountingTts()
    cache = CachedSpeech(engine, tmp_path, max_entries=4, signature="voice-a")
    cache.synthesize("Hello.", "en")
    cache.synthesize("Hello.", "ta")
    assert len(engine.calls) == 2


def test_zero_entries_disables_cache(tmp_path: Path):
    engine = CountingTts()
    cache = CachedSpeech(engine, tmp_path, max_entries=0, signature="voice-a")
    cache.synthesize("Hello.", "en")
    cache.synthesize("Hello.", "en")
    assert len(engine.calls) == 2


def test_unwritable_cache_directory_is_only_a_miss(tmp_path: Path):
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    engine = CountingTts()
    cache = CachedSpeech(engine, blocked, max_entries=4, signature="voice-a")
    assert cache.synthesize("Hello.", "en") == b"WAV:en:Hello."
    assert cache.synthesize("Hello.", "en") == b"WAV:en:Hello."
    assert len(engine.calls) == 2


def test_cache_trims_to_max_entries(tmp_path: Path):
    engine = CountingTts()
    cache = CachedSpeech(engine, tmp_path, max_entries=2, signature="voice-a")
    for text in ("one.", "two.", "three."):
        cache.synthesize(text, "en")
    assert len(list(tmp_path.glob("*.wav"))) == 2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run python -m pytest tests/test_tts_cache.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'brain.tts_cache'`

- [ ] **Step 3: Implement the cache**

```python
# brain/tts_cache.py
"""Bounded on-disk cache for synthesized speech."""
from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path


class CachedSpeech:
    def __init__(self, engine, directory: Path, *, max_entries: int,
                 signature: str = ""):
        self._engine = engine
        self._directory = Path(directory)
        self._max_entries = max(0, max_entries)
        self._signature = signature
        self.hits = 0
        self.misses = 0

    def __getattr__(self, name):
        return getattr(self._engine, name)

    def synthesize(self, text: str, language: str | None = None) -> bytes:
        if self._max_entries == 0 or not text.strip():
            return self._engine.synthesize(text, language)
        key = hashlib.sha256(
            f"{self._signature}|{language or ''}|{text}".encode("utf-8")
        ).hexdigest()
        path = self._directory / f"{key}.wav"
        try:
            if path.is_file():
                self.hits += 1
                return path.read_bytes()
        except OSError:
            pass
        audio = self._engine.synthesize(text, language)
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
            with os.fdopen(fd, "wb") as handle:
                handle.write(audio)
            os.replace(temp_name, path)
            self._trim()
            self.misses += 1
        except OSError:
            pass
        return audio

    def _trim(self) -> None:
        try:
            entries = sorted(self._directory.glob("*.wav"),
                             key=lambda item: item.stat().st_mtime)
        except OSError:
            return
        for old in entries[:max(0, len(entries) - self._max_entries)]:
            try:
                old.unlink()
            except OSError:
                pass
```

- [ ] **Step 4: Wire the cache into `resolve_tts`**

In `brain/voice.py`, replace the body of `resolve_tts` with:

```python
def resolve_tts(settings):
    """Load configured text-to-speech engine, returning engine and status."""
    if settings.tts_engine.casefold() == "off":
        return None, "off"
    if settings.tts_engine.casefold() != "auto":
        return None, f"unsupported BRAIN_TTS_ENGINE value: {settings.tts_engine}"
    try:
        from brain.config import PROJECT_ROOT
        from brain.piper import PiperEngine
        from brain.tts_cache import CachedSpeech

        engine = PiperEngine.discover(settings)
        if settings.tts_cache_entries > 0:
            engine = CachedSpeech(
                engine,
                PROJECT_ROOT / "storage" / "tts_cache",
                max_entries=settings.tts_cache_entries,
                signature="|".join([
                    settings.piper_voice,
                    settings.piper_tamil_voice,
                    str(settings.piper_length_scale),
                    str(settings.piper_sentence_silence),
                ]),
            )
        return engine, "ready"
    except PiperError as exc:
        return None, str(exc)
```

- [ ] **Step 5: Run the cache and voice tests**

Run: `uv run python -m pytest tests/test_tts_cache.py tests/test_voice_piper.py tests/test_api.py -q`
Expected: PASS

- [ ] **Step 6: Commit (only after owner authorization)**

```bash
git add brain/tts_cache.py brain/voice.py tests/test_tts_cache.py
git commit -m "feat(voice): cache synthesized speech on disk"
```

---

### Task 4: Parse voice SSE events in Dart

**Files:**
- Create: `flutter_frontend/lib/src/api/voice_sse.dart`
- Test: `flutter_frontend/test/voice_sse_test.dart`

**Interfaces:**
- Produces: `VoiceEvent`, `VoiceEventType`, `parseSseDataLine(String) -> Map<String, dynamic>?`, `voiceEventFromJson(Map<String, dynamic>) -> VoiceEvent`
- Consumes: nothing

- [ ] **Step 1: Write the failing test**

```dart
// flutter_frontend/test/voice_sse_test.dart
import 'dart:convert';
import 'dart:typed_data';

import 'package:diya_frontend/src/api/voice_sse.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('parser ignores comments and malformed payloads', () {
    expect(parseSseDataLine(': keep-alive'), isNull);
    expect(parseSseDataLine('data: {broken'), isNull);
    expect(parseSseDataLine('event: audio'), isNull);
  });

  test('transcript event carries text, language, confidence and timing', () {
    final event = voiceEventFromJson({
      'type': 'transcript',
      'text': 'What is next?',
      'language': 'en',
      'confidence': 0.91,
      'transcribe_ms': 640,
    });
    expect(event.type, VoiceEventType.transcript);
    expect(event.text, 'What is next?');
    expect(event.language, 'en');
    expect(event.confidence, 0.91);
  });

  test('audio event decodes base64 bytes and final carries timing', () {
    final audio = voiceEventFromJson({
      'type': 'audio',
      'format': 'wav',
      'audio_base64': base64Encode(Uint8List.fromList([1, 2, 3])),
    });
    expect(audio.isAudio, isTrue);
    expect(audio.audio, Uint8List.fromList([1, 2, 3]));

    final finalEvent = voiceEventFromJson({
      'type': 'final',
      'sources': [
        {'name': 'notes.md', 'snippet': 'next is review'},
      ],
      'timing': {'time_to_first_audio_ms': 900, 'voice_total_ms': 2100},
    });
    expect(finalEvent.isFinal, isTrue);
    expect(finalEvent.sources.single['name'], 'notes.md');
    expect(finalEvent.timing['voice_total_ms'], 2100);
  });

  test('speech_error and error map to distinct types', () {
    expect(voiceEventFromJson({'type': 'speech_error', 'detail': 'x'}).isSpeechError,
        isTrue);
    expect(voiceEventFromJson({'type': 'error', 'detail': 'y'}).isError, isTrue);
    expect(voiceEventFromJson({'type': 'unknown'}).type, VoiceEventType.unknown);
  });
}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd flutter_frontend && flutter test test/voice_sse_test.dart`
Expected: FAIL with `Error: Couldn't resolve the package 'diya_frontend'`

- [ ] **Step 3: Implement the model and parser**

```dart
// flutter_frontend/lib/src/api/voice_sse.dart
import 'dart:convert';
import 'dart:typed_data';

enum VoiceEventType {
  transcript,
  delta,
  audio,
  speechError,
  finalEvent,
  error,
  unknown,
}

class VoiceEvent {
  const VoiceEvent({
    required this.type,
    this.text = '',
    this.language = '',
    this.confidence,
    this.audio,
    this.detail = '',
    this.sources = const [],
    this.timing = const {},
  });

  final VoiceEventType type;
  final String text;
  final String language;
  final double? confidence;
  final Uint8List? audio;
  final String detail;
  final List<Map<String, dynamic>> sources;
  final Map<String, dynamic> timing;

  bool get isTranscript => type == VoiceEventType.transcript;
  bool get isDelta => type == VoiceEventType.delta;
  bool get isAudio => type == VoiceEventType.audio;
  bool get isSpeechError => type == VoiceEventType.speechError;
  bool get isFinal => type == VoiceEventType.finalEvent;
  bool get isError => type == VoiceEventType.error;
}

Map<String, dynamic>? parseSseDataLine(String line) {
  if (!line.startsWith('data:')) return null;
  final payload = line.substring(5).trim();
  if (payload.isEmpty) return null;
  try {
    final value = jsonDecode(payload);
    return value is Map<String, dynamic> ? value : null;
  } on FormatException {
    return null;
  }
}

VoiceEvent voiceEventFromJson(Map<String, dynamic> json) {
  final type = switch (json['type']?.toString()) {
    'transcript' => VoiceEventType.transcript,
    'delta' => VoiceEventType.delta,
    'audio' => VoiceEventType.audio,
    'speech_error' => VoiceEventType.speechError,
    'final' => VoiceEventType.finalEvent,
    'error' => VoiceEventType.error,
    _ => VoiceEventType.unknown,
  };
  Uint8List? audio;
  final encoded = json['audio_base64']?.toString();
  if (encoded != null && encoded.isNotEmpty) {
    try {
      audio = base64Decode(encoded);
    } on FormatException {
      audio = null;
    }
  }
  return VoiceEvent(
    type: type,
    text: json['text']?.toString() ?? '',
    language: json['language']?.toString() ?? '',
    confidence: (json['confidence'] as num?)?.toDouble(),
    audio: audio,
    detail: json['detail']?.toString() ?? '',
    sources: (json['sources'] as List? ?? [])
        .whereType<Map>()
        .map((item) => Map<String, dynamic>.from(item))
        .toList(),
    timing: Map<String, dynamic>.from(json['timing'] as Map? ?? {}),
  );
}
```

- [ ] **Step 4: Run the test**

Run: `cd flutter_frontend && flutter test test/voice_sse_test.dart`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit (only after owner authorization)**

```bash
git add flutter_frontend/lib/src/api/voice_sse.dart flutter_frontend/test/voice_sse_test.dart
git commit -m "feat(flutter): parse voice SSE events"
```

---

### Task 5: Add `voiceAskStream` to the API client

**Files:**
- Modify: `flutter_frontend/lib/api_client.dart` (imports and new method near `queryStream`)
- Test: `flutter_frontend/test/voice_ask_client_test.dart`

**Interfaces:**
- Consumes: `parseSseDataLine`, `voiceEventFromJson` from Task 4
- Produces: `Stream<VoiceEvent> voiceAskStream(Uint8List wavBytes, {required String language, bool deepThink = false, String? conversationId, List<Map<String, String>> history = const []})`

- [ ] **Step 1: Write the failing test**

```dart
// flutter_frontend/test/voice_ask_client_test.dart
import 'dart:convert';
import 'dart:typed_data';

import 'package:diya_frontend/api_client.dart';
import 'package:diya_frontend/src/api/voice_sse.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('posts multipart audio and yields typed events', () async {
    late String seenBody;
    final client = DiyaApiClient(
      baseUrl: 'http://example.test',
      username: 'owner',
      password: 'secret',
      client: MockClient((request) async {
        expect(request.method, 'POST');
        expect(request.url.path, '/voice/ask/stream');
        seenBody = utf8.decode(request.bodyBytes, allowMalformed: true);
        return http.Response(
          'data: {"type":"transcript","text":"hello","language":"en"}\n\n'
          'data: {"type":"delta","text":"Hi "}\n\n'
          'data: {"type":"final","sources":[],"timing":{"voice_total_ms":12}}\n\n',
          200,
          headers: {'content-type': 'text/event-stream'},
        );
      }),
    );

    final events = await client
        .voiceAskStream(Uint8List.fromList([1, 2, 3]),
            language: 'auto', history: const [
          {'role': 'user', 'content': 'prior'}
        ])
        .toList();

    expect(seenBody, contains('name="language"'));
    expect(seenBody, contains('prior'));
    expect(events.map((event) => event.type), [
      VoiceEventType.transcript,
      VoiceEventType.delta,
      VoiceEventType.finalEvent,
    ]);
    expect(events.first.text, 'hello');
    expect(events.last.timing['voice_total_ms'], 12);
  });

  test('surfaces an HTTP error as DiyaApiException', () async {
    final client = DiyaApiClient(
      baseUrl: 'http://example.test',
      username: 'owner',
      password: 'secret',
      client: MockClient((_) async =>
          http.Response('{"detail":"Voice input unavailable"}', 503)),
    );
    expect(
      client.voiceAskStream(Uint8List.fromList([1]), language: 'auto'),
      emitsError(isA<DiyaApiException>()),
    );
  });
}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd flutter_frontend && flutter test test/voice_ask_client_test.dart`
Expected: FAIL with `The method 'voiceAskStream' isn't defined`

- [ ] **Step 3: Implement the method**

Add the import at the top of `flutter_frontend/lib/api_client.dart`:

```dart
import 'src/api/voice_sse.dart';
```

Add after `queryStream` (line 257):

```dart
  /// Streams transcript, answer deltas and sentence-sized WAV audio for one
  /// recorded utterance. Cancelling the subscription aborts generation.
  Stream<VoiceEvent> voiceAskStream(
    Uint8List wavBytes, {
    required String language,
    bool deepThink = false,
    String? conversationId,
    List<Map<String, String>> history = const [],
  }) {
    late StreamController<VoiceEvent> controller;
    StreamIterator<String>? lineIterator;

    controller = StreamController<VoiceEvent>(
      onListen: () async {
        final request = http.MultipartRequest('POST', _uri('/voice/ask/stream'))
          ..headers.addAll({..._headers, 'Accept': 'text/event-stream'})
          ..fields['language'] = language
          ..fields['deep_think'] = deepThink.toString()
          ..fields['history'] = jsonEncode(history)
          ..files.add(
            http.MultipartFile.fromBytes('file', wavBytes,
                filename: 'utterance.wav'),
          );
        if (conversationId != null) {
          request.fields['conversation_id'] = conversationId;
        }
        try {
          final response = await _client.send(request);
          if (response.statusCode != 200) {
            final body = await response.stream.bytesToString();
            controller.addError(
              _exceptionFromBody(response.statusCode, body),
            );
            await controller.close();
            return;
          }
          final lines = utf8.decoder
              .bind(response.stream)
              .transform(const LineSplitter());
          lineIterator = StreamIterator<String>(lines);
          while (await lineIterator!.moveNext()) {
            final json = parseSseDataLine(lineIterator!.current);
            if (json != null) controller.add(voiceEventFromJson(json));
          }
          await controller.close();
        } catch (e, stack) {
          if (!controller.isClosed) {
            controller.addError(
              e is DiyaApiException
                  ? e
                  : DiyaApiException('The voice stream failed: $e'),
              stack,
            );
            await controller.close();
          }
        }
      },
      onCancel: () async {
        await lineIterator?.cancel();
        if (!controller.isClosed) await controller.close();
      },
    );
    return controller.stream;
  }
```

- [ ] **Step 4: Run the test**

Run: `cd flutter_frontend && flutter test test/voice_ask_client_test.dart`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit (only after owner authorization)**

```bash
git add flutter_frontend/lib/api_client.dart flutter_frontend/test/voice_ask_client_test.dart
git commit -m "feat(flutter): stream voice turns from /voice/ask/stream"
```

---

### Task 6: Let ChatController own a voice turn

**Files:**
- Modify: `flutter_frontend/lib/src/state/chat_controller.dart`
- Test: `flutter_frontend/test/chat_controller_voice_test.dart`

**Interfaces:**
- Consumes: `VoiceEvent` (Task 4), `DiyaApiClient.voiceAskStream` (Task 5)
- Produces: `Stream<Uint8List> get voiceAudio`, `Future<void> sendVoice(Uint8List wav, {required String language})`, `void handleVoiceEvent(VoiceEvent event)`
- Produces: `stop()` now also cancels an in-flight voice turn

- [ ] **Step 1: Write the failing test**

```dart
// flutter_frontend/test/chat_controller_voice_test.dart
import 'dart:typed_data';

import 'package:diya_frontend/src/api/voice_sse.dart';
import 'package:diya_frontend/src/state/chat_controller.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('transcript, deltas and final shape one answer', () {
    final chat = ChatController();
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.transcript,
      text: 'What is next?',
      language: 'en',
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.delta,
      text: 'Your review. ',
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.delta,
      text: 'At 3 PM.',
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.finalEvent,
      timing: {'voice_total_ms': 1200},
    ));

    expect(chat.messages.first.content, 'What is next?');
    expect(chat.messages.last.content, 'Your review. At 3 PM.');
    expect(chat.messages.last.streaming, isFalse);
    expect(chat.messages.last.timing['voice_total_ms'], 1200);
    expect(chat.busy, isFalse);
  });

  test('audio segments are emitted for playback and errors keep the text', () async {
    final chat = ChatController();
    final audio = <int>[];
    final sub = chat.voiceAudio.listen((bytes) => audio.addAll(bytes));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.transcript,
      text: 'Read this.',
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.delta,
      text: 'Here is the answer.',
    ));
    chat.handleVoiceEvent(VoiceEvent(
      type: VoiceEventType.audio,
      audio: Uint8List.fromList([7, 8]),
    ));
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.speechError,
      detail: 'piper missing',
    ));
    await Future<void>.delayed(Duration.zero);

    expect(audio, [7, 8]);
    expect(chat.error, contains('piper missing'));
    expect(chat.messages.last.content, isNotEmpty);
    await sub.cancel();
    chat.dispose();
  });

  test('voice error event finishes the turn without a phantom answer', () {
    final chat = ChatController();
    chat.handleVoiceEvent(const VoiceEvent(
      type: VoiceEventType.error,
      detail: 'Could not transcribe',
    ));
    expect(chat.error, 'Could not transcribe');
    expect(chat.messages, isEmpty);
    expect(chat.busy, isFalse);
  });
}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd flutter_frontend && flutter test test/chat_controller_voice_test.dart`
Expected: FAIL with `The method 'handleVoiceEvent' isn't defined`

- [ ] **Step 3: Implement the voice path**

Add imports at the top of `chat_controller.dart`:

```dart
import 'dart:typed_data';

import '../api/voice_sse.dart';
```

Add fields near `_querySub`:

```dart
  StreamSubscription<VoiceEvent>? _voiceSub;
  final StreamController<Uint8List> _voiceAudio =
      StreamController<Uint8List>.broadcast();
```

Add getter after `DiyaApiClient? get api`:

```dart
  /// Sentence-sized WAV segments for the current voice answer.
  Stream<Uint8List> get voiceAudio => _voiceAudio.stream;
```

Extract the history builder from `send` and reuse it. Add:

```dart
  List<Map<String, String>> _historyPayload() {
    final priorMessages = messages
        .where((message) =>
            !message.streaming &&
            (message.role == 'user' || message.role == 'assistant') &&
            message.content.trim().isNotEmpty)
        .toList();
    final historyStart =
        priorMessages.length > 8 ? priorMessages.length - 8 : 0;
    return priorMessages.skip(historyStart).map((message) {
      final codePoints = message.content.runes.toList();
      final content = codePoints.length > 2000
          ? String.fromCharCodes(codePoints.skip(codePoints.length - 2000))
          : message.content;
      return <String, String>{'role': message.role, 'content': content};
    }).toList();
  }
```

In `send`, replace the inline `priorMessages`/`history` block with `final history = _historyPayload();`.

Add after `send`:

```dart
  /// Sends one recorded utterance; transcript and audio arrive as events.
  Future<void> sendVoice(Uint8List wav, {required String language}) async {
    final client = _api;
    if (wav.isEmpty || busy || client == null) return;
    busy = true;
    activityStatus = 'Understanding your speech';
    error = null;
    _streamingMessage = null;
    _lastFlush = DateTime.now();
    notifyListeners();
    _voiceSub = client
        .voiceAskStream(
          wav,
          language: language,
          deepThink: deepThink,
          conversationId: mongoReady ? conversationId : null,
          history: _historyPayload(),
        )
        .listen(handleVoiceEvent, onError: _onStreamError, onDone: _onStreamDone);
  }

  void handleVoiceEvent(VoiceEvent event) {
    if (event.isTranscript) {
      final text = event.text.trim();
      if (text.isNotEmpty) {
        messages.add(ChatMessage(role: 'user', content: text));
      }
      _streamingMessage =
          ChatMessage(role: 'assistant', content: '', streaming: true);
      messages.add(_streamingMessage!);
      busy = true;
      activityStatus = 'Thinking through your question';
      scrollTick++;
      notifyListeners();
    } else if (event.isDelta) {
      _pendingDeltas.write(event.text);
      _flushDeltas();
    } else if (event.isAudio) {
      final audio = event.audio;
      if (audio != null && audio.isNotEmpty) _voiceAudio.add(audio);
    } else if (event.isSpeechError) {
      error = 'Voice playback is unavailable: ${event.detail}';
      notifyListeners();
    } else if (event.isFinal) {
      _flushDeltas(force: true);
      final message = _streamingMessage;
      if (message != null) {
        if (message.content.trim().isEmpty) {
          messages.remove(message);
          error = 'Diya returned an empty answer. Please try again.';
        }
        message.streaming = false;
        message.sources = event.sources;
        message.timing = event.timing;
      }
      _streamingMessage = null;
      _voiceSub = null;
      busy = false;
      activityStatus = '';
      unawaited(refreshConversations());
      unawaited(refreshHealth());
      scrollTick++;
      notifyListeners();
    } else if (event.isError) {
      _finishWithError(
        event.detail.isEmpty ? 'Diya could not answer that.' : event.detail,
      );
    }
  }
```

In `stop()`, add `_voiceSub?.cancel(); _voiceSub = null;` next to the existing
subscription cancel. In `_onStreamDone` and `_finishWithError`, also set
`_voiceSub = null;`. In `dispose()`, cancel `_voiceSub` and close the audio
stream:

```dart
    _voiceSub?.cancel();
    _voiceAudio.close();
```

- [ ] **Step 4: Run the test**

Run: `cd flutter_frontend && flutter test test/chat_controller_voice_test.dart`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit (only after owner authorization)**

```bash
git add flutter_frontend/lib/src/state/chat_controller.dart flutter_frontend/test/chat_controller_voice_test.dart
git commit -m "feat(flutter): stream voice turns in ChatController"
```

---

### Task 7: Queue audio playback and record turns without a second transcription

**Files:**
- Modify: `flutter_frontend/lib/src/state/voice_controller.dart`
- Test: `flutter_frontend/test/voice_queue_test.dart`

**Interfaces:**
- Produces: `void enqueueSegment(Uint8List bytes)`, `VoiceStage stage`, `int spokenSegments`
- Produces: `Future<Uint8List?> toggleRecordingForTurn({String language})`
- Consumes: existing `SpeechPlayback` interface and `MicRecording` capture

- [ ] **Step 1: Write the failing test**

```dart
// flutter_frontend/test/voice_queue_test.dart
import 'dart:async';
import 'dart:typed_data';

import 'package:diya_frontend/src/state/voice_controller.dart';
import 'package:flutter_test/flutter_test.dart';

class FakePlayback implements SpeechPlayback {
  FakePlayback() : _completed = StreamController<void>.broadcast();

  final StreamController<void> _completed;
  final List<Uint8List> played = [];
  int stops = 0;

  @override
  Stream<void> get completed => _completed.stream;

  @override
  Future<void> play(Uint8List bytes) async {
    played.add(bytes);
  }

  void finishCurrent() => _completed.add(null);

  @override
  Future<void> stop() async {
    stops++;
  }

  @override
  Future<void> dispose() async {
    await _completed.close();
  }
}

void main() {
  test('segments play in arrival order', () async {
    final playback = FakePlayback();
    final voice = VoiceController(() => null, playback: playback);
    voice.enqueueSegment(Uint8List.fromList([1]));
    voice.enqueueSegment(Uint8List.fromList([2]));
    await Future<void>.delayed(Duration.zero);
    expect(playback.played.map((bytes) => bytes.first), [1]);
    playback.finishCurrent();
    await Future<void>.delayed(Duration.zero);
    expect(playback.played.map((bytes) => bytes.first), [1, 2]);
    playback.finishCurrent();
    await Future<void>.delayed(Duration.zero);
    expect(voice.stage, VoiceStage.idle);
    expect(voice.spokenSegments, 2);
    voice.dispose();
  });

  test('stopping clears queued segments and interrupts playback', () async {
    final playback = FakePlayback();
    final voice = VoiceController(() => null, playback: playback);
    voice.enqueueSegment(Uint8List.fromList([1]));
    voice.enqueueSegment(Uint8List.fromList([2]));
    await Future<void>.delayed(Duration.zero);
    await voice.stopSpeaking();
    playback.finishCurrent();
    await Future<void>.delayed(Duration.zero);
    expect(playback.stops, 1);
    expect(playback.played.length, 1);
    expect(voice.stage, VoiceStage.idle);
    voice.dispose();
  });
}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd flutter_frontend && flutter test test/voice_queue_test.dart`
Expected: FAIL with `The method 'enqueueSegment' isn't defined`

- [ ] **Step 3: Implement the queue and turn recording**

In `voice_controller.dart`, add imports:

```dart
import 'dart:collection';
```

Add above the class:

```dart
enum VoiceStage { idle, listening, transcribing, thinking, speaking, error }
```

Add fields:

```dart
  VoiceStage stage = VoiceStage.idle;
  int spokenSegments = 0;
  final Queue<Uint8List> _speechQueue = Queue<Uint8List>();
  bool _queueRunning = false;
  int _queueGeneration = 0;
  Completer<void>? _segmentCompletion;
```

Add methods:

```dart
  void enqueueSegment(Uint8List bytes) {
    if (bytes.isEmpty) return;
    _speechQueue.add(bytes);
    if (!_queueRunning) unawaited(_drainSpeechQueue());
  }

  void markThinking() {
    stage = VoiceStage.thinking;
    notifyListeners();
  }

  Future<void> _drainSpeechQueue() async {
    if (_queueRunning) return;
    _queueRunning = true;
    final generation = ++_queueGeneration;
    try {
      while (_speechQueue.isNotEmpty && generation == _queueGeneration) {
        final bytes = _speechQueue.removeFirst();
        final finished = Completer<void>();
        _segmentCompletion = finished;
        speaking = true;
        playingId = 'voice';
        stage = VoiceStage.speaking;
        notifyListeners();
        await _playback.play(bytes);
        await finished.future;
        spokenSegments++;
      }
    } on Object {
      stage = VoiceStage.error;
      error = 'Diya could not play this voice reply.';
    } finally {
      _queueRunning = false;
      _segmentCompletion = null;
      if (generation == _queueGeneration) {
        speaking = false;
        playingId = null;
        if (stage == VoiceStage.speaking) stage = VoiceStage.idle;
        notifyListeners();
      }
    }
  }
```

Replace `_onPlaybackCompleted` with:

```dart
  void _onPlaybackCompleted(void _) {
    final completion = _segmentCompletion;
    if (completion != null && !completion.isCompleted) {
      completion.complete();
      return;
    }
    if (!speaking) return;
    speaking = false;
    playingId = null;
    stage = VoiceStage.idle;
    speechCompletionCount++;
    notifyListeners();
  }
```

Replace `stopSpeaking` with:

```dart
  Future<void> stopSpeaking() async {
    _speechGeneration++;
    _queueGeneration++;
    _speechQueue.clear();
    final completion = _segmentCompletion;
    if (completion != null && !completion.isCompleted) completion.complete();
    _segmentCompletion = null;
    final wasSpeaking = speaking;
    speaking = false;
    playingId = null;
    if (stage == VoiceStage.speaking) stage = VoiceStage.idle;
    if (wasSpeaking) {
      await _playback.stop();
      notifyListeners();
    }
  }
```

Add turn recording next to `toggleRecording`:

```dart
  /// Starts a recording, or finishes it and returns the WAV bytes.
  /// Returns null when a recording was started (or nothing was captured).
  Future<Uint8List?> toggleRecordingForTurn({String language = 'auto'}) async {
    if (!recording) {
      await toggleRecording(language: language);
      return null;
    }
    final session = _activeRecording;
    _activeRecording = null;
    _recordingTicker?.cancel();
    _recordingTicker = null;
    recording = false;
    notifyListeners();
    final bytes = await session?.stop();
    stage = bytes == null ? VoiceStage.error : VoiceStage.thinking;
    notifyListeners();
    return bytes;
  }
```

Update `toggleRecording` to set `stage = VoiceStage.listening` when capture
starts, `stage = VoiceStage.transcribing` before its transcribe call, and
`VoiceStage.idle` in its `finally`. Do not change its return type.

In `_drainSpeechQueue`'s `finally`, when the generation still matches and the
queue is empty (natural end, not an interrupt), increment
`speechCompletionCount` once so the voice screen can resume hands-free:

```dart
      if (generation == _queueGeneration) {
        speaking = false;
        playingId = null;
        if (stage == VoiceStage.speaking) stage = VoiceStage.idle;
        if (spokenSegments > 0) speechCompletionCount++;
        notifyListeners();
      }
```

Note `_onPlaybackCompleted` returns early after completing a queued segment, so
it does not increment `speechCompletionCount` per segment; the drain loop owns
that signal.

- [ ] **Step 4: Run the test**

Run: `cd flutter_frontend && flutter test test/voice_queue_test.dart`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit (only after owner authorization)**

```bash
git add flutter_frontend/lib/src/state/voice_controller.dart flutter_frontend/test/voice_queue_test.dart
git commit -m "feat(flutter): queue streamed speech segments"
```

---

### Task 8: Wire streaming voice into the screens

**Files:**
- Modify: `flutter_frontend/lib/main.dart:103-129`
- Modify: `flutter_frontend/lib/src/widgets/chat_page.dart:77-100`
- Modify: `flutter_frontend/lib/src/widgets/voice_conversation_screen.dart:139-165`
- Test: existing `flutter_frontend/test/design_surfaces_test.dart` must stay green

**Interfaces:**
- Consumes: `ChatController.voiceAudio`, `sendVoice`, `stop`; `VoiceController.enqueueSegment`, `toggleRecordingForTurn`, `markThinking`, `stage`
- Produces: no new public API

- [ ] **Step 1: Verify the current tests pass before editing**

Run: `cd flutter_frontend && flutter test`
Expected: PASS (existing suite)

- [ ] **Step 2: Subscribe playback in main wiring**

In `_DiyaHomeState`, add a field:

```dart
  StreamSubscription<Uint8List>? _voiceAudioSub;
```

In `initState`, after `_chat.addListener(...)`:

```dart
    _voiceAudioSub = _chat.voiceAudio.listen(_voice.enqueueSegment);
```

In `dispose`, before `_voice.dispose()`:

```dart
    _voiceAudioSub?.cancel();
```

Add `import 'dart:typed_data';` to `main.dart`.

- [ ] **Step 3: Remove the full-answer auto-speak path**

In `chat_page.dart`, replace `_onChatChanged` (lines 77-100) with:

```dart
  void _onChatChanged() {
    if (chat.scrollTick == _seenTick) return;
    _seenTick = chat.scrollTick;
    WidgetsBinding.instance.addPostFrameCallback((_) => _scrollToEnd());
  }
```

Delete the `_wasBusy` field (line 52) and the `_speechOutputLanguage` getter
only if no remaining references exist; `voice.addListener(_onVoiceChanged)` and
`_onVoiceChanged` stay untouched (they show voice error snackbars and are still
needed). Run `flutter analyze` to confirm no unused members remain.

- [ ] **Step 4: Send recorded turns through the streaming path**

In `voice_conversation_screen.dart`, replace `_toggleMic` with:

```dart
  Future<void> _toggleMic() async {
    if (widget.voice.speaking) await widget.voice.stopSpeaking();
    if (widget.chat.busy) return;
    if (!widget.voice.recording) {
      await widget.voice.toggleRecordingForTurn(language: widget.language);
      return;
    }
    final wav = await widget.voice.toggleRecordingForTurn(
      language: widget.language,
    );
    if (!mounted || wav == null) return;
    widget.voice.markThinking();
    await widget.chat.sendVoice(wav, language: _speechLanguage);
  }

  String get _speechLanguage => widget.language == 'auto'
      ? (widget.chat.sttDefaultLanguage)
      : widget.language;
```

Replace `_interrupt` with:

```dart
  Future<void> _interrupt() async {
    _autoListenTimer?.cancel();
    widget.chat.stop();
    if (widget.voice.speaking) await widget.voice.stopSpeaking();
    if (widget.voice.recording) await widget.voice.cancelRecording();
  }
```

Update `_scheduleHandsFreeListen` (line 94) and `_setHandsFree` (line 109) to
call `toggleRecordingForTurn` instead of `toggleRecording`, since the transcript
now comes from the event stream. Both call sites become:

```dart
      unawaited(widget.voice.toggleRecordingForTurn(language: widget.language));
```

In `_setHandsFree`, the `await widget.voice.toggleRecording(...)` becomes
`await widget.voice.toggleRecordingForTurn(language: widget.language);`.

- [ ] **Step 5: Update the state strip to use the explicit stage**

In `_stateWord`, add before the existing checks:

```dart
    if (widget.voice.stage == VoiceStage.speaking) return 'Speaking';
    if (widget.voice.stage == VoiceStage.thinking) return 'Thinking';
```

Keep the recording/transcribing checks first so active capture wins.

- [ ] **Step 6: Analyze and test**

Run: `cd flutter_frontend && flutter analyze && flutter test`
Expected: no analyzer issues; all tests pass

- [ ] **Step 7: Build the Windows release**

Run: `cd flutter_frontend && flutter build windows --release`
Expected: build succeeds

- [ ] **Step 8: Commit (only after owner authorization)**

```bash
git add flutter_frontend/lib/main.dart flutter_frontend/lib/src/widgets/chat_page.dart flutter_frontend/lib/src/widgets/voice_conversation_screen.dart
git commit -m "feat(flutter): stream voice replies in the voice surface"
```

---

### Task 9: Audit and fix the Sanctuary UI against the mockups

**Files:**
- Create: `docs/superpowers/specs/2026-11-18-ui-gap-audit.md`
- Modify: whichever widgets the audit finds (expected: `app_sidebar.dart`, `chat_header.dart`, `chat_page.dart`, `message_bubble.dart`, `composer_bar.dart`, `voice_conversation_screen.dart`, `welcome_view.dart`, `knowledge_page.dart`, `boot_screen.dart`, `connect_screen.dart`)

**Interfaces:**
- Consumes: the Stitch screens at `C:\Users\owner\Downloads\stitch_diya_ai_assistant_workspace\stitch_diya_ai_assistant_workspace`
- Produces: a written audit with one row per screen and a fixed build

- [ ] **Step 1: Launch the app and have the owner sign in**

Run: `run_diya.bat` (or `flutter_frontend\build\windows\x64\runner\Release\flutter_frontend.exe` after Step 6 of Task 8).
The owner must enter the server address and password once. Do not add an auth
bypass or store the password in the repo.

- [ ] **Step 2: Capture screenshots at four sizes**

Use Windows screen capture (PowerShell `System.Windows.Forms` `CopyFromScreen`)
or the owner's screenshot tool. Save under `docs/superpowers/specs/shots/`:

- 1440x900, 1200x800, 921px wide (just above the nav breakpoint), 900px wide.
- One capture per screen: chat workspace, new chat, voice sanctuary, saved
  knowledge, boot/connect.

- [ ] **Step 3: Write the audit**

Create `docs/superpowers/specs/2026-11-18-ui-gap-audit.md` with a table:
screen, reference file, observed gap, severity, fix file. Check at minimum:

- Sidebar: pinned 280 px with labels above 920 px; rail only below it.
- Header: model pill, connection pill, Think Mode, voice, share, refresh,
  avatar all present and not hidden at 1200 px.
- Chat: user bubble right-aligned with tapered corner; assistant answers flat
  in the 840 px column; code blocks and citations use surface panels.
- Composer: pill omnibar with attach, mic, send; no clipped send circle.
- Welcome: 2x2 prompt cards aligned; lamp orb and state chip centered.
- Voice: ring orb, state word, frequency strip, interrupt control, transcript
  cards; no control hidden while speaking.
- Knowledge: four stat tiles with real values; drop/browse row; filters; file
  cards; empty state.
- Boot/connect: glass card, no dead space, error text readable.
- Contrast: muted text ≥ 4.5:1 on canvas; gold reserved for highlights.

- [ ] **Step 4: Fix each recorded gap**

Apply token-based fixes. Rules: use `DiyaSpacing` and `DiyaType`, never inline
colors; controls that cannot act stay visible but dimmed with a tooltip; no
fake data. After each screen's fixes, re-capture that screen at 1440x900 and
900px and confirm the gap row is resolved.

- [ ] **Step 5: Verify**

Run: `cd flutter_frontend && flutter analyze && flutter test && flutter build windows --release`
Expected: clean analyze, tests pass, release build succeeds. Update the audit
file marking every row fixed or accepted-with-reason.

- [ ] **Step 6: Commit (only after owner authorization)**

```bash
git add docs/superpowers/specs/2026-11-18-ui-gap-audit.md flutter_frontend/lib docs/superpowers/specs/shots
git commit -m "fix(flutter): close Sanctuary UI gaps for the demo surfaces"
```

---

### Task 10: Record measured latency and submission docs

**Files:**
- Create: `docs/voice-latency.md`
- Modify: `README.md` (link the new doc and add a short demo section)

**Interfaces:**
- Consumes: `time_to_first_audio_ms`, `transcribe_ms`, `voice_total_ms` from Task 2

- [ ] **Step 1: Measure three cold and three warm turns**

Start the API; wait for the warm-up log line. For each run, ask one question in
voice mode and read the `final` timing fields from a debug log or the browser
network tab. Record actual milliseconds in `docs/voice-latency.md`:

```markdown
# Voice latency

Machine: RTX 3050 4 GB, 16 GB RAM. English, Piper Amy, Vosk small.

| Run | Model state | Transcribe ms | First audio ms | Total ms |
| --- | --- | --- | --- | --- |
| 1 | cold | <fill from measurement> | ... | ... |
```

Replace every `<fill from measurement>` with the measured number before saving.
If a field is unavailable, write `not reported` and why.

- [ ] **Step 2: Add the README section**

Add a short "Voice demo" section: what is local, how to start `run_diya.bat`,
the language selector, streaming behavior, and a link to `docs/voice-latency.md`.
Do not claim Tamil support unless the Tamil voice was installed and tested; if
not installed, state that English is the demo path.

- [ ] **Step 3: Verify the suite one last time**

Run:
- `uv run python -m pytest -q`
- `cd flutter_frontend && flutter analyze && flutter test`

Expected: full Python suite green; analyzer clean; all Dart tests pass.

- [ ] **Step 4: Commit (only after owner authorization)**

```bash
git add docs/voice-latency.md README.md
git commit -m "docs: record voice latency and demo steps"
```

---

## Self-Review

**Spec coverage**
- Flutter streaming voice: Tasks 4-8.
- Barge-in: Task 7 (`stopSpeaking` clears queue) and Task 8 (`_interrupt` cancels chat).
- Warm-up: Task 1. Timings: Task 2. TTS cache: Task 3.
- UI gap audit against the nine screens, real data only: Task 9.
- Tests and measured numbers: Tasks 1-8 plus Task 10.
- Submission docs and recording script: Task 10 covers README/latency; the
  recording script is an execution artifact produced after Task 9 screenshots,
  not code.

**Placeholder scan:** The only open inputs are measurement values in Task 10,
which are explicitly produced by running the app; no code placeholder remains.

**Type consistency:** `VoiceEvent`/`VoiceEventType` names match between Tasks 4-6.
`voiceAskStream`, `sendVoice`, `handleVoiceEvent`, `enqueueSegment`,
`toggleRecordingForTurn`, `VoiceStage`, `spokenSegments`, `voiceAudio` are used
with the same signatures everywhere they appear.
