"""Streaming voice session: wake word, endpointing, barge-in, spoken replies.

Heavy work (transcription, synthesis, the answer stream) is injected so the
state machine can be tested without FastAPI, Whisper, Piper, or Vosk.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import threading
import time
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path

from brain.speech_stream import SpeechSegmenter

logger = logging.getLogger(__name__)

RATE = 16000
PCM_BYTES_PER_MS = RATE * 2 / 1000
WAKE_PHRASES = ("hey diya", "hi diya", "okay diya")


def pcm16_to_wav(pcm: bytes, rate: int = RATE) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


def frame_ms(frame: bytes) -> float:
    return len(frame) / PCM_BYTES_PER_MS


def rms(frame: bytes) -> float:
    """Root-mean-square level of signed 16-bit little-endian PCM."""
    samples = array("h")
    samples.frombytes(frame[: len(frame) // 2 * 2])
    if not samples:
        return 0.0
    total = 0
    for sample in samples:
        total += sample * sample
    return (total / len(samples)) ** 0.5 / 32768.0


@dataclass
class EndpointEvent:
    kind: str  # none | start | utterance
    pcm: bytes = b""
    duration_ms: float = 0.0


class EnergyEndpointer:
    """Collect one utterance between speech onset and a silence timeout."""

    def __init__(self, *, threshold: float = 0.025, silence_ms: int = 450,
                 min_speech_ms: int = 250, max_utterance_ms: int = 30000,
                 pre_roll_ms: int = 200):
        if not 0 < threshold <= 1:
            raise ValueError("threshold must be within (0, 1]")
        if silence_ms < 100 or min_speech_ms < 50 or max_utterance_ms < 500:
            raise ValueError("invalid endpoint timing")
        self.threshold = threshold
        self.silence_ms = silence_ms
        self.min_speech_ms = min_speech_ms
        self.max_utterance_ms = max_utterance_ms
        self._pre_bytes = int(pre_roll_ms * PCM_BYTES_PER_MS)
        self.reset()

    def reset(self) -> None:
        self._pre: list[bytes] = []
        self._pre_size = 0
        self._frames: list[bytes] = []
        self._voiced_ms = 0.0
        self._total_ms = 0.0
        self._silence_ms = 0.0
        self._started = False

    def push(self, frame: bytes, now_ms: float | None = None) -> EndpointEvent:
        if not frame:
            return EndpointEvent("none")
        level = rms(frame)
        step = frame_ms(frame)
        if not self._started:
            self._pre.append(frame)
            self._pre_size += len(frame)
            while self._pre_size > self._pre_bytes and self._pre:
                self._pre_size -= len(self._pre.pop(0))
            if level < self.threshold:
                return EndpointEvent("none")
            self._started = True
            self._frames = list(self._pre)
            self._total_ms = sum(frame_ms(part) for part in self._frames)
            self._voiced_ms = step
            self._silence_ms = 0.0
            self._pre = []
            self._pre_size = 0
            return EndpointEvent("start")
        self._frames.append(frame)
        self._total_ms += step
        if level >= self.threshold:
            self._voiced_ms += step
            self._silence_ms = 0.0
        else:
            self._silence_ms += step
        if self._silence_ms >= self.silence_ms or self._total_ms >= self.max_utterance_ms:
            return self._finish()
        return EndpointEvent("none")

    def finish(self) -> EndpointEvent:
        if not self._started:
            self.reset()
            return EndpointEvent("none")
        return self._finish()

    def _finish(self) -> EndpointEvent:
        pcm = b"".join(self._frames)
        duration = self._total_ms
        voiced = self._voiced_ms
        self.reset()
        if voiced < self.min_speech_ms:
            return EndpointEvent("none")
        return EndpointEvent("utterance", pcm, duration)


class BargeDetector:
    """Detect sustained speech while Diya is speaking."""

    def __init__(self, *, threshold: float = 0.07, trigger_ms: int = 300,
                 max_frames: int = 75):
        if not 0 < threshold <= 1:
            raise ValueError("threshold must be within (0, 1]")
        if trigger_ms < 100:
            raise ValueError("trigger_ms must be at least 100")
        self.threshold = threshold
        self.trigger_ms = trigger_ms
        self.max_frames = max_frames
        self.reset()

    def reset(self) -> None:
        self._voiced_ms = 0.0
        self._frames: list[bytes] = []

    def push(self, frame: bytes) -> tuple[bool, list[bytes]]:
        if not frame:
            return False, []
        step = frame_ms(frame)
        self._frames.append(frame)
        if len(self._frames) > self.max_frames:
            self._frames.pop(0)
        if rms(frame) >= self.threshold:
            self._voiced_ms += step
        else:
            self._voiced_ms = max(0.0, self._voiced_ms - step)
        if self._voiced_ms >= self.trigger_ms:
            frames = list(self._frames)
            self.reset()
            return True, frames
        return False, []


_models: dict[str, object] = {}
_models_lock = threading.Lock()


def load_vosk_model(model_dir: Path):
    from vosk import Model, SetLogLevel

    key = str(model_dir)
    with _models_lock:
        if key not in _models:
            SetLogLevel(-1)
            _models[key] = Model(key)
        return _models[key]


class VoskWakeSpotter:
    """Grammar-restricted "hey diya" detection on 16 kHz PCM frames."""

    def __init__(self, model_dir: Path, recognizer_factory=None,
                 phrases: tuple[str, ...] = WAKE_PHRASES):
        self.phrases = tuple(phrase.strip().lower() for phrase in phrases)
        if recognizer_factory is not None:
            self._rec = recognizer_factory(model_dir)
        else:
            from vosk import KaldiRecognizer

            model = load_vosk_model(Path(model_dir))
            grammar = json.dumps([*self.phrases, "[unk]"])
            self._rec = KaldiRecognizer(model, RATE, grammar)

    def push(self, frame: bytes) -> bool:
        if not frame:
            return False
        if not self._rec.AcceptWaveform(frame):
            return False
        try:
            text = str(json.loads(self._rec.Result()).get("text") or "").strip().lower()
        except (TypeError, ValueError):
            text = ""
        self._rec.Reset()
        return any(phrase in text for phrase in self.phrases)

    def reset(self) -> None:
        self._rec.Reset()


class VoskStreamRecognizer:
    """Full-vocabulary recognizer used only for visible partial transcripts."""

    def __init__(self, model_dir: Path, recognizer_factory=None):
        if recognizer_factory is not None:
            self._rec = recognizer_factory(model_dir)
        else:
            from vosk import KaldiRecognizer

            self._rec = KaldiRecognizer(load_vosk_model(Path(model_dir)), RATE)

    def partial(self, frame: bytes) -> str:
        if not frame:
            return ""
        self._rec.AcceptWaveform(frame)
        try:
            return str(json.loads(self._rec.PartialResult()).get("partial") or "").strip()
        except (TypeError, ValueError):
            return ""

    def reset(self) -> None:
        self._rec.Reset()


@dataclass
class SessionConfig:
    language: str = "en"
    wake: bool = False
    hands_free: bool = False
    barge_in: bool = True
    vad_threshold: float = 0.025
    barge_threshold: float = 0.07
    silence_ms: int = 450
    min_speech_ms: int = 250
    max_utterance_ms: int = 30000
    barge_ms: int = 300


class VoiceSession:
    """One live voice conversation.

    ``answer`` is an async generator over API-style events (delta/final/error).
    ``transcribe`` receives a WAV byte string and returns
    ``{"text": ..., "language": ...}``. ``synthesize`` returns WAV bytes.
    """

    def __init__(self, *, config: SessionConfig, answer, transcribe,
                 synthesize, wake_spotter=None, stream_recognizer=None):
        self.config = config
        self._answer = answer
        self._transcribe = transcribe
        self._synthesize = synthesize
        self._wake = wake_spotter
        self._stream = stream_recognizer
        self._out: asyncio.Queue | None = None
        self._answer_task: asyncio.Task | None = None
        self._endpointer = EnergyEndpointer(
            threshold=config.vad_threshold, silence_ms=config.silence_ms,
            min_speech_ms=config.min_speech_ms,
            max_utterance_ms=config.max_utterance_ms)
        self._barge = BargeDetector(
            threshold=config.barge_threshold, trigger_ms=config.barge_ms)
        self.state = "idle"
        self._wake_ms: float | None = None
        self._first_audio_at: float | None = None
        self._turn_started_at = time.perf_counter()
        self._partial = ""

    # -- protocol -------------------------------------------------------

    async def _send(self, kind: str, **fields) -> None:
        if self._out is not None:
            await self._out.put({"type": kind, **fields})

    async def _set_state(self, state: str) -> None:
        self.state = state
        await self._send("status", text=state)

    # -- main loop ------------------------------------------------------

    async def run(self, inbox: asyncio.Queue, outbox: asyncio.Queue) -> None:
        self._out = outbox
        hello = await inbox.get()
        if hello is None:
            return
        kind, payload = hello
        if kind != "hello":
            await self._send("error", detail="The first message must be hello.")
            return
        self.config = SessionConfig(
            language=str(payload.get("language") or "en"),
            wake=bool(payload.get("wake")),
            hands_free=bool(payload.get("hands_free")),
            barge_in=bool(payload.get("barge_in", True)),
            vad_threshold=self.config.vad_threshold,
            barge_threshold=self.config.barge_threshold,
            silence_ms=self.config.silence_ms,
            min_speech_ms=self.config.min_speech_ms,
            max_utterance_ms=self.config.max_utterance_ms,
            barge_ms=self.config.barge_ms)
        if self.config.wake and self._wake is None:
            self.config.wake = False
            await self._send(
                "error",
                detail="Wake word is unavailable: the Vosk model is not installed.")
        await self._send("ready", wake=bool(self._wake), hands_free=self.config.hands_free)
        await self._set_state("wake_listening" if self.config.wake else "listening")
        self._endpointer.reset()
        self._barge.reset()

        while True:
            message = await inbox.get()
            if message is None:
                break
            kind, payload = message
            if kind == "close":
                break
            if kind == "mode":
                await self._update_mode(payload)
            elif kind == "interrupt":
                await self._interrupt()
            elif kind == "stop":
                if self.state == "listening":
                    await self._finish_turn(self._endpointer.finish())
                else:
                    await self._interrupt()
            elif kind == "listen":
                if self.state in {"idle", "listening", "wake_listening"}:
                    self._barge.reset()
                    self._endpointer.reset()
                    if self._stream is not None:
                        self._stream.reset()
                    await self._set_state(
                        "wake_listening" if self.config.wake else "listening")
            elif kind == "audio":
                await self._on_audio(payload)
        await self._interrupt()
        await self._send("status", text="closed")

    async def _update_mode(self, payload: dict) -> None:
        if "hands_free" in payload:
            self.config.hands_free = bool(payload["hands_free"])
        if "wake" in payload:
            self.config.wake = bool(payload["wake"]) and self._wake is not None
        if "barge_in" in payload:
            self.config.barge_in = bool(payload["barge_in"])
        if self.state in {"idle", "wake_listening", "listening"}:
            self.state = "wake_listening" if self.config.wake else "listening"
            self._endpointer.reset()
            self._barge.reset()
            await self._send("status", text=self.state)

    async def _on_audio(self, frame: bytes) -> None:
        if self.state == "speaking":
            if not self.config.barge_in:
                return
            triggered, frames = self._barge.push(frame)
            if triggered:
                await self._interrupt()
                self._seed_listening(frames)
            return
        if self.state == "wake_listening":
            if self._wake is not None and self._wake.push(frame):
                self._wake_ms = time.perf_counter() - self._turn_started_at
                await self._send("wake")
                await self._set_state("listening")
                self._endpointer.reset()
            return
        if self.state != "listening":
            return
        event = self._endpointer.push(frame)
        if self._stream is not None:
            partial = self._stream.partial(frame)
            if partial and partial != self._partial:
                self._partial = partial
                await self._send("partial", text=partial)
        if event.kind == "utterance":
            await self._finish_turn(event)

    def _seed_listening(self, frames: list[bytes]) -> None:
        self.state = "listening"
        self._endpointer.reset()
        if self._stream is not None:
            self._stream.reset()
        for frame in frames:
            self._endpointer.push(frame)

    async def _finish_turn(self, event: EndpointEvent) -> None:
        self._partial = ""
        if self._stream is not None:
            self._stream.reset()
        if event.kind != "utterance" or not event.pcm:
            await self._send("status", text="listening")
            return
        if self._answer_task is not None and not self._answer_task.done():
            self._answer_task.cancel()
            await asyncio.gather(self._answer_task, return_exceptions=True)
        self._turn_started_at = time.perf_counter()
        self._first_audio_at = None
        self._answer_task = asyncio.create_task(self._respond(
            event.pcm, endpoint_ms=round(event.duration_ms)))

    async def _respond(self, pcm: bytes, *, endpoint_ms: int) -> None:
        started = time.perf_counter()
        await self._set_state("thinking")
        try:
            result = await asyncio.to_thread(self._transcribe, pcm16_to_wav(pcm))
        except Exception as exc:  # loud: the client must see why
            await self._send("error",
                             detail=f"Transcription failed ({type(exc).__name__}): {exc}")
            await self._recover()
            return
        text = str(result.get("text") or "").strip()
        transcribe_ms = round((time.perf_counter() - started) * 1000)
        await self._send("transcript", text=text,
                         language=result.get("language"),
                         transcribe_ms=transcribe_ms)
        if not text:
            await self._send("status", text="listening")
            await self._recover()
            return
        segmenter = SpeechSegmenter()
        first_token_ms: int | None = None
        final_event: dict | None = None
        try:
            async for event in self._answer(text):
                kind = event.get("type")
                if kind == "delta":
                    if first_token_ms is None:
                        first_token_ms = round((time.perf_counter() - started) * 1000)
                    await self._send("delta", text=event.get("text", ""))
                    for segment in segmenter.feed(event.get("text", "")):
                        await self._speak(segment)
                elif kind in {"status", "mode"}:
                    await self._send(kind, **{k: v for k, v in event.items()
                                              if k != "type"})
                elif kind == "final":
                    for segment in segmenter.feed("", final=True):
                        await self._speak(segment)
                    final_event = event
                    break
                elif kind == "error":
                    await self._send("error", detail=event.get("detail", "Answer failed."))
                    await self._recover()
                    return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._send("error",
                             detail=f"Answer failed ({type(exc).__name__}): {exc}")
            await self._recover()
            return
        if final_event is not None:
            timing = dict(final_event.get("timing") or {})
            timing.update({
                "endpoint_ms": endpoint_ms,
                "transcribe_ms": transcribe_ms,
                "time_to_first_token_ms": first_token_ms,
                "time_to_first_audio_ms": (
                    round((self._first_audio_at - started) * 1000)
                    if self._first_audio_at else None),
                "voice_total_ms": round((time.perf_counter() - started) * 1000),
            })
            if self._wake_ms is not None:
                timing["wake_ms"] = round(self._wake_ms * 1000)
            await self._send("final", sources=final_event.get("sources", []),
                             timing=timing)
        await self._recover()

    async def _speak(self, segment: str) -> None:
        audio = await asyncio.to_thread(
            self._synthesize, segment, self.config.language)
        if not audio:
            return
        if self._first_audio_at is None:
            self._first_audio_at = time.perf_counter()
        if self.state != "speaking":
            await self._set_state("speaking")
        await self._send("audio", format="wav",
                         audio_base64=base64.b64encode(audio).decode("ascii"))

    async def _recover(self) -> None:
        self._barge.reset()
        self._endpointer.reset()
        if self._stream is not None:
            self._stream.reset()
        await self._set_state(
            "listening" if self.config.hands_free else "idle")

    async def _interrupt(self) -> None:
        task = self._answer_task
        self._answer_task = None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await self._send("interrupted")
        self._barge.reset()
        if self.state in {"thinking", "speaking"}:
            await self._set_state(
                "listening" if self.config.hands_free else "idle")
