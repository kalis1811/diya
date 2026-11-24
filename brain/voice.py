class VoiceError(RuntimeError):
    pass


class PiperError(VoiceError):
    pass


class PhononError(VoiceError):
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
    selected = settings.tts_engine.casefold()
    if selected == "off":
        return None, "off"
    if selected not in {"auto", "phonon"}:
        return None, f"unsupported BRAIN_TTS_ENGINE value: {settings.tts_engine}"
    from brain.config import PROJECT_ROOT
    from brain.piper import PiperEngine
    from brain.tts_cache import CachedSpeech

    piper = None
    piper_error = ""
    try:
        piper = PiperEngine.discover(settings)
    except PiperError as exc:
        piper_error = str(exc)
    if selected == "auto" and piper is None:
        return None, piper_error

    if selected == "phonon":
        from brain import software_log
        from brain.phonon import PhononEngine, PhononRouter

        phonon = PhononEngine(
            model=settings.phonon_model,
            voice=settings.phonon_voice,
            quant=settings.phonon_quant,
            hf_token=settings.hf_token,
        )

        def note_failure(exc):
            software_log.record(
                settings, "voice_tts",
                f"Phonon speech failed; the Piper voice answered instead: {exc}")

        engine = PhononRouter(phonon, piper, on_failure=note_failure)
        signature = "|".join([
            "phonon", settings.phonon_model, settings.phonon_voice,
            settings.phonon_quant, settings.piper_voice,
            settings.piper_tamil_voice, str(settings.piper_length_scale),
            str(settings.piper_sentence_silence),
        ])
        status = "ready" if piper is not None else (
            "phonon ready; Piper unavailable, so Tamil and Phonon fallback are off "
            f"({piper_error})")
    else:
        engine = piper
        signature = "|".join([
            settings.piper_voice,
            settings.piper_tamil_voice,
            str(settings.piper_length_scale),
            str(settings.piper_sentence_silence),
        ])
        status = "ready"

    if settings.tts_cache_entries > 0:
        engine = CachedSpeech(
            engine,
            PROJECT_ROOT / "storage" / "tts_cache",
            max_entries=settings.tts_cache_entries,
            signature=signature,
        )
    return engine, status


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
