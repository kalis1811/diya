import asyncio
import io
import json
import time
import wave

import pytest

from brain.voice_session import (
    BargeDetector,
    EnergyEndpointer,
    SessionConfig,
    VoiceSession,
    VoskWakeSpotter,
    VoskStreamRecognizer,
    pcm16_to_wav,
    rms,
)

FRAME_SAMPLES = 320  # 20 ms at 16 kHz


def tone(level: float = 0.3) -> bytes:
    value = int(level * 32767)
    return value.to_bytes(2, "little", signed=True) * FRAME_SAMPLES


SILENCE = tone(0.0)


def wav_frames(data: bytes) -> tuple[int, int, int]:
    with wave.open(io.BytesIO(data)) as w:
        return w.getframerate(), w.getnchannels(), w.getnframes()


def wav_is_decodable(data: bytes) -> bool:
    return wav_frames(data) == (16000, 1, FRAME_SAMPLES)


class FakeTranscriber:
    def __init__(self, text="what is the schedule", language="en"):
        self.text = text
        self.language = language
        self.calls = []

    def __call__(self, wav: bytes):
        self.calls.append(wav)
        return {"text": self.text, "language": self.language}


class FakeSynth:
    def __init__(self):
        self.spoken = []

    def __call__(self, text: str, language: str) -> bytes:
        self.spoken.append(text)
        return ("WAV:" + text).encode()


async def drive(session: VoiceSession, hello: dict, messages: list[tuple]):
    inbox: asyncio.Queue = asyncio.Queue()
    outbox: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(session.run(inbox, outbox))
    await inbox.put(("hello", hello))
    for message in messages:
        await inbox.put(message)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and session.state == "idle":
        await asyncio.sleep(0.005)
    while time.monotonic() < deadline:
        if not inbox.empty():
            await asyncio.sleep(0.005)
            continue
        answer = session._answer_task
        if answer is not None:
            await asyncio.wait_for(answer, 5)
            break
        if session.state in {"idle", "listening", "wake_listening"}:
            break
        await asyncio.sleep(0.005)
    await inbox.put(("close", None))
    await asyncio.wait_for(task, 5)
    events = []
    while not outbox.empty():
        events.append(outbox.get_nowait())
    return events


def kinds(events):
    return [event["type"] for event in events]


def test_rms_and_wav_wrapper_round_trip():
    assert rms(tone(0.5)) == pytest.approx(0.5, abs=0.01)
    assert rms(SILENCE) == 0.0
    assert wav_is_decodable(pcm16_to_wav(tone()))


def test_endpointer_collects_utterance_with_preroll_and_trims_to_speech():
    endpointer = EnergyEndpointer(threshold=0.05, silence_ms=200,
                                  min_speech_ms=100, pre_roll_ms=100)
    assert endpointer.push(SILENCE).kind == "none"
    assert endpointer.push(tone()).kind == "start"
    for _ in range(4):
        assert endpointer.push(tone()).kind == "none"
    events = [endpointer.push(SILENCE) for _ in range(10)]
    final = [event for event in events if event.kind == "utterance"]
    assert len(final) == 1
    # 100 ms of pre-roll + 5 loud frames + the closing silence frames.
    assert final[0].duration_ms >= 200


def test_endpointer_discards_coughs_shorter_than_min_speech():
    endpointer = EnergyEndpointer(threshold=0.05, silence_ms=120,
                                  min_speech_ms=500)
    endpointer.push(tone())
    events = [endpointer.push(SILENCE) for _ in range(10)]
    assert all(event.kind == "none" for event in events)


def test_endpointer_finish_flushes_in_progress_speech():
    endpointer = EnergyEndpointer(threshold=0.05, silence_ms=500,
                                  min_speech_ms=100)
    for _ in range(5):
        endpointer.push(tone())
    event = endpointer.finish()
    assert event.kind == "utterance"
    assert event.pcm


def test_barge_detector_needs_sustained_speech():
    barge = BargeDetector(threshold=0.05, trigger_ms=200)
    assert barge.push(tone())[0] is False
    triggered = False
    frames: list[bytes] = []
    for _ in range(12):
        triggered, frames = barge.push(tone())
        if triggered:
            break
    assert triggered is True
    assert frames
    barge.reset()
    assert barge.push(SILENCE)[0] is False


class FakeRec:
    def __init__(self, results=(), partials=()):
        self.results = list(results)
        self.partials = list(partials)
        self.accepts = 0
        self.resets = 0

    def AcceptWaveform(self, _frame):
        self.accepts += 1
        return self.accepts <= len(self.results) if self.results else False

    def Result(self):
        text = self.results.pop(0) if self.results else ""
        return json.dumps({"text": text})

    def PartialResult(self):
        return json.dumps({"partial": self.partials.pop(0) if self.partials else ""})

    def Reset(self):
        self.resets += 1


def test_wake_spotter_matches_grammar_phrases():
    rec = FakeRec(results=["hey diya"])
    spotter = VoskWakeSpotter("unused", recognizer_factory=lambda _dir: rec)
    assert spotter.push(tone()) is True
    assert rec.resets == 1


def test_wake_spotter_ignores_other_speech():
    rec = FakeRec(results=["turn on the lights"])
    spotter = VoskWakeSpotter("unused", recognizer_factory=lambda _dir: rec)
    assert spotter.push(tone()) is False


def test_stream_recognizer_surfaces_partials():
    rec = FakeRec(partials=["what", "what is"])
    recognizer = VoskStreamRecognizer("unused", recognizer_factory=lambda _dir: rec)
    assert recognizer.partial(tone()) == "what"
    assert recognizer.partial(tone()) == "what is"


def make_answers(*chunks, final_extra=None):
    async def answer(_question):
        for chunk in chunks:
            yield {"type": "delta", "text": chunk}
        yield {"type": "final", "sources": ["calendar"], "timing": final_extra or {}}

    return answer


def test_turn_runs_endpoint_transcribe_answer_speak():
    transcriber = FakeTranscriber()
    synth = FakeSynth()
    session = VoiceSession(
        config=SessionConfig(), answer=make_answers("It is at noon. ", "Bring notes."),
        transcribe=transcriber, synthesize=synth,
        stream_recognizer=VoskStreamRecognizer(
            "unused", recognizer_factory=lambda _dir: FakeRec(partials=["what"])))
    messages = [("audio", tone()) for _ in range(15)]
    messages += [("audio", SILENCE) for _ in range(25)]
    events = asyncio.run(drive(
        session, {"language": "en", "hands_free": False}, messages))

    seen = kinds(events)
    assert seen[0] == "ready"
    assert seen[1] == "status" and events[1]["text"] == "listening"
    assert "partial" in seen
    transcript_index = seen.index("transcript")
    assert events[transcript_index]["text"] == "what is the schedule"
    assert isinstance(events[transcript_index]["transcribe_ms"], int)
    audio = [event for event in events if event["type"] == "audio"]
    assert len(audio) == 2
    assert synth.spoken == ["It is at noon.", "Bring notes."]
    final = next(event for event in events if event["type"] == "final")
    assert final["sources"] == ["calendar"]
    assert final["timing"]["endpoint_ms"] >= 250
    assert final["timing"]["time_to_first_audio_ms"] >= 0
    assert final["timing"]["voice_total_ms"] >= final["timing"]["transcribe_ms"]
    final_index = seen.index("final")
    assert any(event.get("text") == "idle"
               for event in events[final_index:])
    assert seen[-1] == "status" and events[-1]["text"] == "closed"
    rate, channels, frames = wav_frames(transcriber.calls[0])
    assert (rate, channels) == (16000, 1)
    assert frames > FRAME_SAMPLES


def test_wake_mode_requires_phrase_before_listening():
    class FakeWake:
        def __init__(self):
            self.pushes = 0

        def push(self, _frame):
            self.pushes += 1
            return self.pushes == 3

        def reset(self):
            pass

    session = VoiceSession(
        config=SessionConfig(), answer=make_answers("Hi."),
        transcribe=FakeTranscriber(), synthesize=FakeSynth(),
        wake_spotter=FakeWake())
    events = asyncio.run(drive(session, {"wake": True, "hands_free": False}, [
        ("audio", SILENCE), ("audio", SILENCE), ("audio", SILENCE),
    ]))
    seen = kinds(events)
    assert events[0]["type"] == "ready" and events[0]["wake"] is True
    assert events[1]["text"] == "wake_listening"
    assert "wake" in seen
    wake_index = seen.index("wake")
    assert events[wake_index + 1]["text"] == "listening"


def test_missing_wake_model_is_reported_not_silently_ignored():
    session = VoiceSession(
        config=SessionConfig(), answer=make_answers("Hi."),
        transcribe=FakeTranscriber(), synthesize=FakeSynth())
    events = asyncio.run(drive(session, {"wake": True}, []))
    error = next(event for event in events if event["type"] == "error")
    assert "Vosk model" in error["detail"]
    ready = next(event for event in events if event["type"] == "ready")
    assert ready["wake"] is False


def test_empty_transcript_returns_to_listening_without_answering():
    async def answer(_question):  # pragma: no cover - must not run
        raise AssertionError("answer ran for an empty transcript")
        yield  # noqa: unreachable

    session = VoiceSession(
        config=SessionConfig(), answer=answer,
        transcribe=FakeTranscriber(text="   "), synthesize=FakeSynth())
    messages = [("audio", tone()) for _ in range(15)]
    messages += [("audio", SILENCE) for _ in range(25)]
    events = asyncio.run(drive(session, {"hands_free": True}, messages))
    assert "transcript" in kinds(events)
    assert "delta" not in kinds(events)
    assert events[-2]["type"] == "status" and events[-2]["text"] == "listening"


def test_stop_message_flushes_speech_without_trailing_silence():
    session = VoiceSession(
        config=SessionConfig(), answer=make_answers("Done."),
        transcribe=FakeTranscriber(), synthesize=FakeSynth())
    messages = [("audio", tone()) for _ in range(20)]
    messages.append(("stop", None))
    events = asyncio.run(drive(session, {}, messages))
    assert "transcript" in kinds(events)
    assert "final" in kinds(events)


def test_barge_in_cancels_the_answer_and_returns_to_idle():
    async def answer(_question):
        yield {"type": "delta", "text": "This answer is long. "}
        await asyncio.Event().wait()
        yield {"type": "final", "sources": [], "timing": {}}

    session = VoiceSession(
        config=SessionConfig(barge_in=True), answer=answer,
        transcribe=FakeTranscriber(), synthesize=FakeSynth())

    async def scenario():
        inbox: asyncio.Queue = asyncio.Queue()
        outbox: asyncio.Queue = asyncio.Queue()
        task = asyncio.create_task(session.run(inbox, outbox))
        await inbox.put(("hello", {"hands_free": False}))
        for _ in range(15):
            await inbox.put(("audio", tone()))
        for _ in range(25):
            await inbox.put(("audio", SILENCE))
        events = []
        while True:
            event = await asyncio.wait_for(outbox.get(), 5)
            events.append(event)
            if event["type"] == "audio":
                break
        for _ in range(20):
            await inbox.put(("audio", tone()))
        await inbox.put(("close", None))
        await asyncio.wait_for(task, 5)
        while not outbox.empty():
            events.append(outbox.get_nowait())
        return events

    events = asyncio.run(scenario())
    assert "interrupted" in kinds(events)
    assert "final" not in kinds(events)
    # Barge-in means the user is already talking, so the session re-listens.
    assert session.state == "listening"


def test_listen_message_rearms_an_idle_session():
    session = VoiceSession(
        config=SessionConfig(), answer=make_answers("Done."),
        transcribe=FakeTranscriber(), synthesize=FakeSynth())

    async def scenario():
        inbox: asyncio.Queue = asyncio.Queue()
        outbox: asyncio.Queue = asyncio.Queue()
        task = asyncio.create_task(session.run(inbox, outbox))
        await inbox.put(("hello", {"hands_free": False}))
        await asyncio.wait_for(outbox.get(), 5)
        await asyncio.wait_for(outbox.get(), 5)
        for _ in range(20):
            await inbox.put(("audio", tone()))
        for _ in range(45):
            await inbox.put(("audio", SILENCE))
        seen = []
        while True:
            event = await asyncio.wait_for(outbox.get(), 5)
            seen.append(event)
            if event.get("text") == "idle":
                break
        assert "transcript" in kinds(seen)
        await inbox.put(("listen", None))
        rearmed = await asyncio.wait_for(outbox.get(), 5)
        assert rearmed == {"type": "status", "text": "listening"}
        await inbox.put(("close", None))
        await asyncio.wait_for(task, 5)

    asyncio.run(scenario())
