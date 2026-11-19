import io
import json
import struct
import threading
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path

from brain.voice import VoskError

SETUP_HINT = "run: uv run python scripts/setup_voice.py"

_CHUNK_FRAMES = 4000  # VENOM-proven Kaldi chunk size


@dataclass
class Transcript:
    text: str
    confidence: float | None
    language: str = "en"


class VoskEngine:
    def __init__(self, model_dir: Path, recognizer_factory=None, *, language="en"):
        self.model_dir = Path(model_dir)
        self._factory = recognizer_factory
        self.language = language
        self.supported_languages = [language]
        self.supports_auto_language_detection = False
        self._model = None
        self._lock = threading.Lock()

    @classmethod
    def discover(cls, settings, *, models_root: Path | None = None) -> "VoskEngine":
        from brain.config import PROJECT_ROOT
        root = Path(models_root) if models_root else PROJECT_ROOT / "storage" / "models" / "vosk"
        candidate = Path(settings.vosk_model)
        model_dir = candidate if candidate.is_absolute() else root / settings.vosk_model
        if not model_dir.is_dir():
            raise VoskError(
                f"Vosk model not found at {model_dir} - {SETUP_HINT} "
                f"(or set BRAIN_VOSK_MODEL to an absolute path)")
        return cls(model_dir, language=settings.vosk_language)

    def _make_recognizer(self, rate: int):
        if self._factory is not None:
            return self._factory(self.model_dir, rate)
        with self._lock:
            if self._model is None:
                from vosk import Model, SetLogLevel
                SetLogLevel(-1)
                self._model = Model(str(self.model_dir))
            from vosk import KaldiRecognizer
            return KaldiRecognizer(self._model, rate)

    def warm_up(self) -> None:
        """Load the Kaldi model into memory before the first request."""
        self._make_recognizer(16000)

    def transcribe(self, wav_bytes: bytes, language: str | None = None) -> Transcript:
        from brain.voice import normalize_language
        requested = normalize_language(language)
        if requested is not None and requested != self.language:
            raise VoskError(
                f"The configured Vosk model supports {self.language}, not {requested}. "
                "Select Faster-Whisper for Tamil or change BRAIN_VOSK_LANGUAGE.")
        raw, channels, rate, sampwidth = self._decode_wav(wav_bytes)
        if sampwidth != 2:
            raise VoskError(
                f"unsupported WAV sample width {sampwidth} bytes - record 16-bit PCM")
        mono = self._downmix(raw, channels)
        try:
            rec = self._make_recognizer(rate)
            set_words = getattr(rec, "SetWords", None)
            if set_words is not None:
                set_words(True)
            chunk = _CHUNK_FRAMES * 2
            results = []
            for i in range(0, len(mono), chunk):
                if rec.AcceptWaveform(mono[i:i + chunk]):
                    results.append(self._parse_result(rec.Result(), "segment"))
            results.append(self._parse_result(rec.FinalResult(), "final"))
        except VoskError:
            raise
        except Exception as e:
            raise VoskError(
                f"Vosk recognition failed ({type(e).__name__}): {e}") from e
        text = " ".join((item.get("text") or "").strip()
                         for item in results if (item.get("text") or "").strip())
        confs = [word["conf"] for item in results
                 for word in (item.get("result") or []) if "conf" in word]
        confidence = round(sum(confs) / len(confs), 3) if confs else 0.0
        return Transcript(text=text, confidence=confidence, language=self.language)

    @staticmethod
    def _parse_result(raw: str, result_kind: str) -> dict:
        try:
            result = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as e:
            raise VoskError(f"Vosk returned an invalid {result_kind} result: {e}") from e
        if not isinstance(result, dict):
            raise VoskError(f"Vosk returned an invalid {result_kind} result object")
        return result

    @staticmethod
    def _decode_wav(wav_bytes: bytes) -> tuple[bytes, int, int, int]:
        try:
            with wave.open(io.BytesIO(wav_bytes)) as w:
                channels = w.getnchannels()
                rate = w.getframerate()
                sampwidth = w.getsampwidth()
                raw = w.readframes(w.getnframes())
        except (wave.Error, struct.error, EOFError) as e:
            raise VoskError(f"not a decodable WAV file: {e}") from e
        return raw, channels, rate, sampwidth

    @staticmethod
    def _downmix(raw: bytes, channels: int) -> bytes:
        if channels == 1:
            return raw
        samples = array("h")
        samples.frombytes(raw)
        mono = array("h", (sum(samples[i:i + channels]) // channels
                           for i in range(0, len(samples), channels)))
        return mono.tobytes()
