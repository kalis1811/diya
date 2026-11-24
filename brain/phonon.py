"""Phonon (Gradium) text-to-speech engine.

Phonon is a streaming TTS built on Kyutai Pocket TTS. The runtime (`ptts`)
is a project dependency; model weights download from Hugging Face on first
use. `phonon-40m-en` is gated and CC BY-NC 4.0; `phonon-31m-en` is Apache 2.0.
Both are English-only, so Tamil stays on the Piper Tamil voice.
"""

from __future__ import annotations

import io
import os
import threading
import wave

import numpy as np

from brain.voice import PhononError

DEFAULT_MODEL = "hf://gradium/phonon-40m-en"
INSTALL_HINT = "Install the Phonon runtime with: uv sync (ptts is a project dependency)"
GATED_HINT = (
    " The 40M weights are gated on Hugging Face: accept the license at "
    "https://huggingface.co/gradium/phonon-40m-en and set BRAIN_HF_TOKEN."
)

_MODELS: dict[tuple, object] = {}
_MODEL_ERRORS: dict[tuple, "PhononError"] = {}
_MODELS_LOCK = threading.Lock()


def _load_with_hints(model_name: str, load):
    try:
        return load()
    except PhononError:
        raise
    except ImportError as exc:
        raise PhononError(
            f"Phonon runtime is not installed: {exc}. {INSTALL_HINT}") from exc
    except Exception as exc:
        detail = str(exc).strip()[:400]
        hint = GATED_HINT if "gated" in detail.casefold() else ""
        raise PhononError(
            f"Could not load Phonon model {model_name}: {detail}.{hint}") from exc


def _shared_model(key: tuple, load):
    model = _MODELS.get(key)
    if model is not None:
        return model
    with _MODELS_LOCK:
        model = _MODELS.get(key)
        if model is not None:
            return model
        error = _MODEL_ERRORS.get(key)
        if error is not None:
            raise error
        try:
            model = _load_with_hints(key[0], load)
        except PhononError as exc:
            # Retrying a gated or missing model on every sentence would hit
            # Hugging Face repeatedly; fail fast until restart.
            _MODEL_ERRORS[key] = exc
            raise
        _MODELS[key] = model
        return model


def _wav_bytes(audio, sample_rate: int) -> bytes:
    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    if samples.size == 0:
        raise PhononError("Phonon produced empty audio")
    if not np.any(samples):
        raise PhononError(
            "Phonon produced silent audio for the requested text; the model "
            "may not support this language")
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(sample_rate))
        wav.writeframes(pcm.tobytes())
    return buffer.getvalue()


class PhononEngine:
    def __init__(self, model: str = DEFAULT_MODEL, voice: str | None = None,
                 quant: str = "q8_0", hf_token: str = "", lang: str = "en",
                 loader=None):
        self.model = model
        self.voice = voice or None
        self.quant = quant
        self.hf_token = hf_token.strip()
        self.lang = lang
        self._loader = loader
        self._cache_key = (model, lang, quant, self.voice) if loader is None else None
        self._model = None
        self._load_error = None
        self._lock = threading.RLock()

    @property
    def sample_rate(self) -> int:
        return int(self._ensure_model().sample_rate)

    def _build(self):
        import ptts

        if self.hf_token:
            os.environ.setdefault("HF_TOKEN", self.hf_token)
        return ptts.TTS(self.model, lang=self.lang, quant=self.quant,
                        voice=self.voice)

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        if self._cache_key is not None:
            self._model = _shared_model(self._cache_key, self._build)
            return self._model
        with self._lock:
            if self._model is None and self._load_error is None:
                try:
                    self._model = _load_with_hints(self.model, self._loader)
                except PhononError as exc:
                    self._load_error = exc
                    raise
            if self._load_error is not None:
                raise self._load_error
            return self._model

    def warm_up(self) -> None:
        self._ensure_model()

    def synthesize(self, text: str, language: str | None = None) -> bytes:
        if not text.strip():
            raise PhononError("refusing to synthesize empty text")
        code = (language or self.lang).casefold().replace("_", "-").split("-")[0]
        if code == "ta":
            raise PhononError(
                "Phonon has no Tamil voice; route Tamil speech to Piper instead.")
        with self._lock:
            model = self._ensure_model()
            supported = [item.casefold() for item in getattr(model, "languages", [])]
            if supported and code not in supported:
                raise PhononError(
                    f"Phonon model {self.model} does not support language '{language}'.")
            try:
                audio = model.synth(text, voice=self.voice)
            except PhononError:
                raise
            except Exception as exc:
                raise PhononError(f"Phonon synthesis failed: {exc}") from exc
            return _wav_bytes(audio, model.sample_rate)


class PhononRouter:
    """English speech through Phonon, everything else through a fallback engine.

    A Phonon failure is reported once through `on_failure` and falls back to
    the other engine so a voice turn still plays instead of going silent.
    """

    def __init__(self, primary, fallback=None, on_failure=None):
        self._primary = primary
        self._fallback = fallback
        self._on_failure = on_failure
        self._warned = False
        self._route = threading.local()

    def __getattr__(self, name):
        return getattr(self._primary, name)

    @property
    def served_fallback(self) -> bool:
        """True when the last synthesize() on this thread used the fallback.

        Speech caches use this to avoid storing Piper audio under the
        Phonon cache key, which would replay after Phonon recovers.
        """
        return getattr(self._route, "fallback", False)

    def warm_up(self) -> None:
        self._primary.warm_up()

    def synthesize(self, text: str, language: str | None = None) -> bytes:
        code = (language or "en").casefold().replace("_", "-").split("-")[0]
        if code != "en" and self._fallback is not None:
            self._route.fallback = True
            return self._fallback.synthesize(text, language)
        try:
            audio = self._primary.synthesize(text, language)
        except PhononError as exc:
            if self._fallback is None:
                raise
            if not self._warned and self._on_failure is not None:
                self._warned = True
                self._on_failure(exc)
            self._route.fallback = True
            return self._fallback.synthesize(text, language)
        self._route.fallback = False
        return audio
