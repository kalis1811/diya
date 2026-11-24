import io
import wave

import numpy as np
import pytest

from brain.phonon import PhononEngine, PhononError, PhononRouter
from brain.tts_cache import CachedSpeech


class FakeModel:
    languages = ["en"]
    sample_rate = 24000
    voices = ["default"]

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls = []

    def synth(self, text, **kwargs):
        if self.fail:
            raise RuntimeError("decoder exploded")
        self.calls.append((text, kwargs))
        return np.full(2400, 0.1, dtype=np.float32)


def read_wav(audio: bytes) -> tuple[int, int, int, int]:
    with wave.open(io.BytesIO(audio), "rb") as wav:
        return (wav.getnchannels(), wav.getsampwidth(),
                wav.getframerate(), wav.getnframes())


def test_synthesize_returns_mono_16bit_wav():
    model = FakeModel()
    engine = PhononEngine(loader=lambda: model)
    audio = engine.synthesize("Hello, this is Diya.")
    assert audio.startswith(b"RIFF")
    assert read_wav(audio) == (1, 2, 24000, 2400)
    assert len(model.calls) == 1


def test_empty_text_is_rejected():
    engine = PhononEngine(loader=lambda: FakeModel())
    with pytest.raises(PhononError, match="empty"):
        engine.synthesize("   ")


def test_unsupported_language_is_rejected():
    engine = PhononEngine(loader=lambda: FakeModel())
    with pytest.raises(PhononError, match="Tamil"):
        engine.synthesize("vanakkam", language="ta")


def test_model_is_loaded_once_across_calls():
    builds = []

    def loader():
        builds.append(1)
        return FakeModel()

    engine = PhononEngine(loader=loader)
    engine.synthesize("one")
    engine.synthesize("two")
    assert len(builds) == 1


def test_missing_runtime_reports_install_hint():
    def loader():
        raise ImportError("No module named 'ptts'")

    engine = PhononEngine(loader=loader)
    with pytest.raises(PhononError, match="ptts"):
        engine.synthesize("hello")


def test_gated_model_error_mentions_license_and_token():
    def loader():
        raise RuntimeError(
            "Access to model gradium/phonon-40m-en is restricted (GatedRepo)")

    engine = PhononEngine(loader=loader)
    with pytest.raises(PhononError, match="BRAIN_HF_TOKEN"):
        engine.synthesize("hello")


def test_load_failure_is_not_retried_per_sentence():
    calls = []

    def loader():
        calls.append(1)
        raise RuntimeError("boom")

    engine = PhononEngine(loader=loader)
    for _ in range(2):
        with pytest.raises(PhononError):
            engine.synthesize("hello")
    assert len(calls) == 1


def test_silent_output_is_reported_as_failure():
    class SilentModel(FakeModel):
        def synth(self, text, **kwargs):
            return np.zeros(2400, dtype=np.float32)

    engine = PhononEngine(loader=lambda: SilentModel())
    with pytest.raises(PhononError, match="silent"):
        engine.synthesize("hello")


class FakeSpeech:
    def __init__(self, name: str, audio: bytes = b"audio", fail: bool = False):
        self.name = name
        self.audio = audio
        self.fail = fail
        self.languages = []

    def synthesize(self, text, language=None):
        if self.fail:
            raise PhononError(f"{self.name} failed")
        self.languages.append(language)
        return self.audio


def test_router_sends_tamil_to_fallback_and_english_to_primary():
    primary, fallback = FakeSpeech("phonon"), FakeSpeech("piper")
    router = PhononRouter(primary, fallback)

    assert router.synthesize("hello", language="en") == b"audio"
    assert primary.languages == ["en"]
    assert fallback.languages == []

    assert router.synthesize("vanakkam", language="ta") == b"audio"
    assert fallback.languages == ["ta"]


def test_router_falls_back_to_piper_when_phonon_fails():
    warnings = []
    primary = FakeSpeech("phonon", fail=True)
    fallback = FakeSpeech("piper", audio=b"piper-audio")
    router = PhononRouter(primary, fallback, on_failure=warnings.append)

    assert router.synthesize("hello", language="en") == b"piper-audio"
    assert len(warnings) == 1
    assert "phonon failed" in str(warnings[0])


def test_fallback_audio_is_not_cached_under_the_phonon_signature(tmp_path):
    primary = FakeSpeech("phonon", fail=True)
    fallback = FakeSpeech("piper", audio=b"piper-audio")
    router = PhononRouter(primary, fallback, on_failure=lambda _exc: None)
    cache = CachedSpeech(router, tmp_path, max_entries=8, signature="phonon|test")

    assert cache.synthesize("hello", language="en") == b"piper-audio"
    primary.fail = False
    assert cache.synthesize("hello", language="en") == b"audio"


def test_phonon_audio_is_cached(tmp_path):
    primary = FakeSpeech("phonon")
    router = PhononRouter(primary, FakeSpeech("piper"))
    cache = CachedSpeech(router, tmp_path, max_entries=8, signature="phonon|test")

    assert cache.synthesize("hello", language="en") == b"audio"
    assert cache.synthesize("hello", language="en") == b"audio"
    assert primary.languages == ["en"]


def test_router_without_fallback_surfaces_phonon_error():
    router = PhononRouter(FakeSpeech("phonon", fail=True), None)
    with pytest.raises(PhononError):
        router.synthesize("hello", language="en")


def test_resolve_tts_phonon_mode_builds_language_router(monkeypatch):
    from types import SimpleNamespace

    import brain.piper as piper_module
    import brain.voice as voice_module

    class FakePiper:
        @classmethod
        def discover(cls, settings):
            return cls()

        def synthesize(self, text, language=None):
            return b"piper-audio"

    monkeypatch.setattr(piper_module, "PiperEngine", FakePiper)
    settings = SimpleNamespace(
        tts_engine="phonon", tts_cache_entries=0,
        phonon_model="hf://fake", phonon_voice="", phonon_quant="q8_0",
        hf_token="", piper_voice="en_US-amy-medium", piper_tamil_voice="",
        piper_length_scale=1.0, piper_sentence_silence=0.2)

    engine, status = voice_module.resolve_tts(settings)

    assert status == "ready"
    assert isinstance(engine, PhononRouter)
    assert engine.synthesize("vanakkam", language="ta") == b"piper-audio"

\r\n