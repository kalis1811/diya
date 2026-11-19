class VoiceError(RuntimeError):
    pass


class PiperError(VoiceError):
    pass


class VoskError(VoiceError):
    pass


class FasterWhisperError(VoiceError):
    pass


def normalize_language(language: str | None) -> str | None:
    """Normalize supported UI locale tags into STT language codes."""
    if language is None or language.casefold() in {"", "auto"}:
        return None
    value = language.casefold().replace("_", "-")
    if value in {"en", "en-us", "en-in", "english"}:
        return "en"
    if value in {"ta", "ta-in", "tamil"}:
        return "ta"
    raise ValueError("language must be auto, English, or Tamil")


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


def resolve_stt(settings):
    if settings.stt_engine.casefold() == "off":
        return None, "off"
    selected = settings.stt_engine.casefold()
    if selected not in {"auto", "vosk", "faster-whisper"}:
        return None, f"unsupported BRAIN_STT_ENGINE value: {settings.stt_engine}"
    if selected in {"auto", "vosk"}:
        try:
            from brain.vosk_stt import VoskEngine
            return VoskEngine.discover(settings), "ready"
        except VoskError as exc:
            if selected == "vosk":
                return None, str(exc)
            vosk_error = str(exc)
    else:
        vosk_error = ""
    try:
        from brain.faster_whisper_stt import FasterWhisperEngine
        return FasterWhisperEngine.discover(settings), "ready"
    except FasterWhisperError as exc:
        return None, str(exc) if selected == "faster-whisper" else (
            f"Vosk unavailable ({vosk_error}); Faster-Whisper unavailable ({exc})")
