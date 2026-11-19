import dataclasses
from pathlib import Path

from brain.config import Settings, get_settings


def test_defaults_match_spec():
    s = Settings()
    assert s.llm_provider == "ollama"
    assert s.web_search_provider == "newsapi"
    assert s.ollama_host == "http://localhost:11434"
    assert s.llm_model == "hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M"
    assert s.embed_model == "qwen3-embedding:0.6b"
    assert s.chunk_size == 512
    assert s.chunk_overlap == 50
    assert s.top_k == 5
    assert s.api_port == 8400
    assert s.keep_alive == "30m"
    assert s.deep_think_max_tokens == 3072
    assert s.min_score == 0.25
    assert s.ollama_num_ctx == 8192


def test_voice_defaults_match_spec():
    s = Settings()
    assert s.tts_engine == "auto"
    assert s.stt_engine == "auto"
    assert s.piper_exe == ""  # empty = auto-discover under tools/piper
    assert s.piper_voice == "en_US-amy-medium"
    assert s.piper_length_scale == 1.0
    assert s.piper_sentence_silence == 0.2
    assert s.piper_timeout_seconds == 60
    assert s.vosk_model == "vosk-model-small-en-us-0.15"
    assert s.vosk_language == "en"
    assert s.whisper_model == "small"
    assert s.whisper_device == "cpu"
    assert s.whisper_compute_type == "int8"
    assert s.vad_threshold == 0.025
    assert s.vad_silence_ms == 700
    assert s.vad_min_speech_ms == 350
    assert s.vad_max_utterance_seconds == 30


def test_voice_env_override(monkeypatch):
    monkeypatch.setenv("BRAIN_TTS_ENGINE", "off")
    monkeypatch.setenv("BRAIN_PIPER_EXE", "D:/elsewhere/piper.exe")
    monkeypatch.setenv("BRAIN_PIPER_VOICE", "en_US-lessac-medium")
    monkeypatch.setenv("BRAIN_PIPER_LENGTH_SCALE", "0.9")
    monkeypatch.setenv("BRAIN_PIPER_SENTENCE_SILENCE", "0.35")
    monkeypatch.setenv("BRAIN_PIPER_TIMEOUT_SECONDS", "90")
    monkeypatch.setenv("BRAIN_VOSK_MODEL", "vosk-model-en-us-0.22")
    monkeypatch.setenv("BRAIN_VOSK_LANGUAGE", "en")
    monkeypatch.setenv("BRAIN_STT_ENGINE", "faster-whisper")
    monkeypatch.setenv("BRAIN_WHISPER_MODEL", "base")
    monkeypatch.setenv("BRAIN_VAD_THRESHOLD", "0.04")
    monkeypatch.setenv("BRAIN_VAD_SILENCE_MS", "850")
    monkeypatch.setenv("BRAIN_VAD_MIN_SPEECH_MS", "500")
    monkeypatch.setenv("BRAIN_VAD_MAX_UTTERANCE_SECONDS", "45")
    get_settings.cache_clear()
    s = get_settings()
    assert s.tts_engine == "off"
    assert s.stt_engine == "faster-whisper"
    assert s.piper_exe == "D:/elsewhere/piper.exe"
    assert s.piper_voice == "en_US-lessac-medium"
    assert s.piper_length_scale == 0.9
    assert s.piper_sentence_silence == 0.35
    assert s.piper_timeout_seconds == 90
    assert s.vosk_model == "vosk-model-en-us-0.22"
    assert s.stt_engine == "faster-whisper"
    assert s.whisper_model == "base"
    assert s.vad_threshold == 0.04
    assert s.vad_silence_ms == 850
    assert s.vad_min_speech_ms == 500
    assert s.vad_max_utterance_seconds == 45
    get_settings.cache_clear()  # don't leak into other tests


def test_ollama_num_ctx_env_override(monkeypatch):
    monkeypatch.setenv("BRAIN_OLLAMA_NUM_CTX", "16384")
    get_settings.cache_clear()
    assert get_settings().ollama_num_ctx == 16384
    get_settings.cache_clear()


def test_autonomy_level_defaults_to_observe(monkeypatch):
    monkeypatch.delenv("BRAIN_AUTONOMY_LEVEL", raising=False)
    get_settings.cache_clear()
    assert get_settings().autonomy_level == 0


def test_autonomy_level_env_override(monkeypatch):
    monkeypatch.setenv("BRAIN_AUTONOMY_LEVEL", "3")
    get_settings.cache_clear()
    assert get_settings().autonomy_level == 3


def test_autonomy_level_rejects_out_of_range_values():
    import pytest

    with pytest.raises(ValueError, match="between 0 and 3"):
        Settings(autonomy_level=4)


def test_llm_provider_rejects_unconfigured_backend():
    import pytest

    with pytest.raises(ValueError, match="llm_provider"):
        Settings(llm_provider="unknown")


def test_web_search_provider_validation():
    import pytest

    with pytest.raises(ValueError, match="web_search_provider"):
        Settings(web_search_provider="unknown")


def test_google_news_rss_provider_is_supported_without_api_key():
    assert Settings(web_search_provider="google-news-rss").web_search_provider == "google-news-rss"
    assert Settings(web_search_provider="google").web_search_provider == "google"
    assert Settings(web_search_provider="tavily", tavily_api_key="configured-secret").tavily_api_key == "configured-secret"


def test_invalid_environment_search_provider_falls_back_without_blocking_startup(monkeypatch):
    monkeypatch.setenv("BRAIN_WEB_SEARCH_PROVIDER", "misconfigured-value")
    get_settings.cache_clear()
    try:
        assert get_settings().web_search_provider == "newsapi"
    finally:
        get_settings.cache_clear()


def test_raw_dirs_categories():
    s = Settings(raw_dir=Path("C:/tmp/x"))
    assert set(s.raw_dirs) == {"docs", "web", "chats"}
    assert s.raw_dirs["docs"] == Path("C:/tmp/x") / "docs"


def test_settings_are_frozen():
    s = Settings()
    try:
        s.top_k = 9
        raise AssertionError("Settings should be frozen")
    except dataclasses.FrozenInstanceError:
        pass


def test_vad_settings_reject_invalid_values():
    import pytest

    with pytest.raises(ValueError, match="vad_threshold"):
        Settings(vad_threshold=0)
    with pytest.raises(ValueError, match="vad_silence_ms"):
        Settings(vad_silence_ms=100)
    with pytest.raises(ValueError, match="vad_min_speech_ms"):
        Settings(vad_min_speech_ms=10)
    with pytest.raises(ValueError, match="vad_max_utterance_seconds"):
        Settings(vad_max_utterance_seconds=1000)


def test_piper_speech_settings_reject_invalid_values():
    import pytest

    with pytest.raises(ValueError, match="piper_length_scale"):
        Settings(piper_length_scale=2.1)
    with pytest.raises(ValueError, match="piper_sentence_silence"):
        Settings(piper_sentence_silence=-0.1)
    with pytest.raises(ValueError, match="piper_timeout_seconds"):
        Settings(piper_timeout_seconds=301)


def test_env_override(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM_MODEL", "brain-persona")
    monkeypatch.setenv("BRAIN_API_PORT", "9999")
    monkeypatch.setenv("BRAIN_INDEX_PATH", "D:/elsewhere/idx")
    get_settings.cache_clear()
    s = get_settings()
    assert s.llm_model == "brain-persona"
    assert s.api_port == 9999
    assert s.index_path == Path("D:/elsewhere/idx")
    get_settings.cache_clear()  # don't leak into other tests
