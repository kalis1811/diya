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


def test_resolve_tts_wraps_discovered_engine_with_cache(monkeypatch):
    from brain.config import Settings
    from brain.voice import resolve_tts

    class FakePiper:
        tamil_voice = None

        @classmethod
        def discover(cls, _settings):
            return cls()

        def synthesize(self, text, language=None):
            return b"wav"

    monkeypatch.setattr("brain.piper.PiperEngine", FakePiper)
    engine, status = resolve_tts(Settings(tts_cache_entries=4))
    assert status == "ready"
    assert isinstance(engine, CachedSpeech)
    assert engine.tamil_voice is None
