"""Optional CPU-friendly multilingual Faster-Whisper speech recognition."""
from __future__ import annotations

import io
import threading
from pathlib import Path

from brain.voice import FasterWhisperError, normalize_language
from brain.vosk_stt import Transcript

SETUP_HINT = "run: uv run python scripts/setup_whisper.py --model small"


class FasterWhisperEngine:
    def __init__(self, model_dir: Path, *, device="cpu", compute_type="int8",
                 model_factory=None):
        self.model_dir = Path(model_dir)
        self.device = device
        self.compute_type = compute_type
        self.supported_languages = ["en", "ta"]
        self.supports_auto_language_detection = True
        self._factory = model_factory
        self._model = None
        self._lock = threading.Lock()

    @classmethod
    def discover(cls, settings, *, models_root: Path | None = None):
        from brain.config import PROJECT_ROOT

        root = Path(models_root) if models_root else PROJECT_ROOT / "storage" / "models" / "whisper"
        candidate = Path(settings.whisper_model)
        model_dir = candidate if candidate.is_absolute() else root / candidate
        if not (model_dir / "model.bin").is_file():
            raise FasterWhisperError(
                f"Faster-Whisper model not found at {model_dir} ({SETUP_HINT}).")
        try:
            import faster_whisper  # noqa: F401
        except ImportError as exc:
            raise FasterWhisperError(
                "Faster-Whisper is not installed; run `uv sync --extra whisper`."
            ) from exc
        return cls(model_dir, device=settings.whisper_device,
                   compute_type=settings.whisper_compute_type)

    def _load_model(self):
        with self._lock:
            if self._model is None:
                try:
                    if self._factory is not None:
                        self._model = self._factory(
                            str(self.model_dir), self.device, self.compute_type)
                    else:
                        from faster_whisper import WhisperModel
                        self._model = WhisperModel(
                            str(self.model_dir), device=self.device,
                            compute_type=self.compute_type)
                except Exception as exc:
                    raise FasterWhisperError(
                        f"Could not load the local Faster-Whisper model: {exc}") from exc
            return self._model

    def warm_up(self) -> None:
        """Load the CTranslate2 model before the first request."""
        self._load_model()

    def transcribe(self, wav_bytes: bytes, language: str | None = None) -> Transcript:
        requested = normalize_language(language)
        try:
            model = self._load_model()
            segments, info = model.transcribe(
                io.BytesIO(wav_bytes), language=requested, beam_size=3,
                vad_filter=False, condition_on_previous_text=False)
            parts = []
            for segment in segments:
                text = str(getattr(segment, "text", "")).strip()
                if text:
                    parts.append(text)
            detected = getattr(info, "language", requested or "")
            return Transcript(
                text=" ".join(parts), confidence=None,
                language=detected or None)
        except FasterWhisperError:
            raise
        except Exception as exc:
            raise FasterWhisperError(
                f"Faster-Whisper recognition failed ({type(exc).__name__}): {exc}") from exc
