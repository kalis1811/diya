import io
import subprocess
import tempfile
import wave
from collections.abc import Callable
from pathlib import Path

from brain.voice import PiperError

Runner = Callable[[list[str], bytes], tuple[int, bytes]]

SETUP_HINT = "run: uv run python scripts/setup_voice.py"


def _default_runner(cmd: list[str], stdin_bytes: bytes,
                   timeout_seconds: int = 60) -> tuple[int, bytes]:
    proc = subprocess.run(cmd, input=stdin_bytes, capture_output=True,
                          timeout=timeout_seconds)
    return proc.returncode, proc.stderr


class PiperEngine:
    def __init__(self, exe: Path, voice: Path, runner: Runner | None = None, *,
                 tamil_voice: Path | None = None,
                 length_scale: float = 1.0, sentence_silence: float = 0.2,
                 timeout_seconds: int = 60):
        self.exe = Path(exe)
        self.voice = Path(voice)
        self.tamil_voice = Path(tamil_voice) if tamil_voice else None
        self.timeout_seconds = timeout_seconds
        self._run = runner or (
            lambda cmd, data: _default_runner(cmd, data, self.timeout_seconds))
        self.length_scale = length_scale
        self.sentence_silence = sentence_silence

    @classmethod
    def discover(cls, settings, *, tools_dir: Path | None = None,
                 models_dir: Path | None = None) -> "PiperEngine":
        from brain.config import PROJECT_ROOT
        tools = Path(tools_dir) if tools_dir else PROJECT_ROOT / "tools" / "piper"
        models = Path(models_dir) if models_dir else PROJECT_ROOT / "storage" / "models" / "piper"
        exe = Path(settings.piper_exe) if settings.piper_exe else tools / "piper.exe"
        if not exe.is_file():
            raise PiperError(
                f"Piper executable not found at {exe} - {SETUP_HINT} "
                f"(or set BRAIN_PIPER_EXE)")
        voice = cls._resolve_voice(models, settings.piper_voice)
        tamil_voice = cls._resolve_voice(models, settings.piper_tamil_voice) if settings.piper_tamil_voice else None
        return cls(exe, voice, tamil_voice=tamil_voice,
                   length_scale=settings.piper_length_scale,
                   sentence_silence=settings.piper_sentence_silence,
                   timeout_seconds=settings.piper_timeout_seconds)

    @staticmethod
    def _resolve_voice(models_dir: Path, preferred: str) -> Path:
        candidates = sorted(p for p in models_dir.glob("*.onnx")
                            if p.with_suffix(".onnx.json").is_file())
        exact = models_dir / f"{preferred}.onnx"
        if exact in candidates:
            return exact
        if not candidates:
            raise PiperError(
                f"No Piper voice (*.onnx with .onnx.json sidecar) found under {models_dir} "
                f"- {SETUP_HINT}")
        raise PiperError(
            f"Piper voice '{preferred}' not found under {models_dir}; "
            f"installed voices: {', '.join(c.name for c in candidates)}")

    def synthesize(self, text: str, language: str | None = None) -> bytes:
        if not text.strip():
            raise PiperError("refusing to synthesize empty text")
        voice = self.voice
        if language and language.casefold().replace("_", "-").split("-")[0] == "ta":
            if self.tamil_voice is None:
                raise PiperError("Tamil speech output is not configured. Set BRAIN_PIPER_TAMIL_VOICE to an installed Tamil Piper voice.")
            voice = self.tamil_voice
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            out_path = Path(tmp.name)
        try:
            cmd = [str(self.exe), "-m", str(voice), "-f", str(out_path),
                   "--length_scale", str(self.length_scale),
                   "--sentence_silence", str(self.sentence_silence)]
            try:
                code, stderr = self._run(cmd, text.encode("utf-8"))
            except subprocess.TimeoutExpired as e:
                raise PiperError(
                    f"Piper synthesis timed out after {self.timeout_seconds} seconds.") from e
            except OSError as e:
                raise PiperError(f"could not start Piper: {e} - {SETUP_HINT}") from e
            if code != 0:
                detail = stderr.decode(errors="replace").strip()[:300]
                raise PiperError(
                    f"piper exited {code}: {detail or 'no stderr'} - "
                    f"{SETUP_HINT} if the binary or voice is broken")
            if not out_path.is_file():
                raise PiperError("piper reported success but produced no WAV file")
            audio = out_path.read_bytes()
            try:
                with wave.open(io.BytesIO(audio), "rb") as wav:
                    channels = wav.getnchannels()
                    sample_width = wav.getsampwidth()
                    sample_rate = wav.getframerate()
                    frame_count = wav.getnframes()
                    pcm = wav.readframes(frame_count)
            except (wave.Error, EOFError) as e:
                raise PiperError(f"piper produced an invalid WAV file: {e}") from e
            expected_bytes = frame_count * channels * sample_width
            if channels < 1 or sample_width < 1 or sample_rate < 1 or frame_count < 1:
                raise PiperError("piper produced an empty or invalid WAV file")
            if len(pcm) != expected_bytes:
                raise PiperError("piper produced a truncated WAV file")
            if not any(pcm):
                # An all-zero clip means the voice could not speak the text
                # (usually garbled bytes or an unsupported language); returning
                # it as "success" would play silence to the owner.
                raise PiperError(
                    "piper produced silent audio for the requested text; the "
                    "configured voice may not support this language")
            return audio
        finally:
            out_path.unlink(missing_ok=True)

    def warm_up(self) -> None:
        """Prime the Piper binary and voice file in the OS file cache.

        Piper loads its voice per process, so this does not keep state in
        memory; it removes cold disk reads from the first demo segment.
        """
        self.synthesize("Diya is ready.")
