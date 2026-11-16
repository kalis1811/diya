from types import SimpleNamespace

import pytest

from brain.config import Settings
from brain.faster_whisper_stt import FasterWhisperEngine
from brain.voice import FasterWhisperError, normalize_language


def test_language_tags_normalize_for_local_recognizers():
    assert normalize_language("auto") is None
    assert normalize_language("en-US") == "en"
    assert normalize_language("ta-IN") == "ta"
    with pytest.raises(ValueError, match="English, or Tamil"):
        normalize_language("fr")


def test_discover_requires_model_to_be_present_locally(tmp_path):
    settings = Settings(whisper_model="small")
    with pytest.raises(FasterWhisperError, match="setup_whisper.py"):
        FasterWhisperEngine.discover(settings, models_root=tmp_path)


def test_transcribe_uses_selected_language_and_local_model(tmp_path):
    model_dir = tmp_path / "small"
    model_dir.mkdir()
    (model_dir / "model.bin").write_bytes(b"model")
    calls = []

    class FakeModel:
        def transcribe(self, audio, **kwargs):
            calls.append((audio.read(), kwargs))
            return [
                SimpleNamespace(text=" Vanakkam "),
                SimpleNamespace(text="Diya"),
            ], SimpleNamespace(language="ta", language_probability=0.98)

    engine = FasterWhisperEngine(
        model_dir,
        model_factory=lambda path, device, compute_type: FakeModel(),
    )
    result = engine.transcribe(b"wav bytes", language="ta-IN")

    assert result.text == "Vanakkam Diya"
    assert result.language == "ta"
    assert result.confidence is None
    assert calls[0][0] == b"wav bytes"
    assert calls[0][1] == {
        "language": "ta",
        "beam_size": 3,
        "vad_filter": False,
        "condition_on_previous_text": False,
    }


def test_model_is_loaded_once(tmp_path):
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "model.bin").write_bytes(b"model")
    loads = []

    class FakeModel:
        def transcribe(self, _audio, **_kwargs):
            return [], SimpleNamespace(language="en")

    engine = FasterWhisperEngine(
        model_dir,
        model_factory=lambda *args: loads.append(args) or FakeModel(),
    )
    engine.transcribe(b"audio")
    engine.transcribe(b"audio")
    assert len(loads) == 1
