from types import SimpleNamespace

import httpx

from brain.diagnostics import collect_diagnostics
from brain.config import Settings


def test_diagnostics_report_model_and_voice_readiness_without_starting_models():
    settings = Settings(llm_model="nemotron:latest")

    def get(url, timeout):
        assert timeout == 3.0
        assert url.endswith("/api/tags")
        return SimpleNamespace(status_code=200,
                               json=lambda: {"models": [
                                   {"name": "nemotron:latest"},
                                   {"name": "qwen3-embedding:0.6b"},
                               ]})

    report = collect_diagnostics(settings, tts_status="ready", stt_status="ready",
                                 recent_log=[], http_get=get)
    by_name = {item["component"]: item for item in report["checks"]}
    assert by_name["ollama"]["severity"] == "info"
    assert by_name["embedding_model"]["severity"] == "info"
    assert by_name["configuration"]["severity"] == "info"
    assert by_name["text_to_speech"]["severity"] == "info"
    assert by_name["speech_recognition"]["severity"] == "info"
    assert report["summary"]["errors"] == 0
    assert "does not probe devices" in by_name["audio_devices"]["evidence"]


def test_diagnostics_report_unavailable_ollama_and_recent_failure():
    settings = Settings(ollama_host="http://127.0.0.1:11434")

    def get(url, timeout):
        raise httpx.ConnectError("connection refused")

    report = collect_diagnostics(
        settings, tts_status="off", stt_status="missing local model",
        recent_log=[{"category": "indexing_failed", "summary": "safe summary"}],
        http_get=get)
    by_name = {item["component"]: item for item in report["checks"]}
    assert by_name["ollama"]["severity"] == "error"
    assert "ConnectError" in by_name["ollama"]["evidence"]
    assert by_name["embedding_model"]["severity"] == "error"
    assert by_name["recent_exceptions"]["severity"] == "warning"
    assert by_name["text_to_speech"]["severity"] == "warning"
    assert report["summary"] == {"total": len(report["checks"]), "errors": 2,
                                 "warnings": 3}


def test_diagnostics_checks_sie_model_list_separately_from_ollama():
    settings = Settings(embed_backend="sie", embed_model="sentence-transformers/all-MiniLM-L6-v2")

    def get(url, timeout):
        assert timeout == 3.0
        if url.endswith("/api/tags"):
            return SimpleNamespace(status_code=200,
                                   json=lambda: {"models": [{"name": settings.llm_model}]})
        assert url.endswith("/v1/models")
        return SimpleNamespace(status_code=200,
                               json=lambda: {"models": [{"name": settings.embed_model}]})

    report = collect_diagnostics(settings, tts_status="off", stt_status="off",
                                 recent_log=[], http_get=get)
    by_name = {item["component"]: item for item in report["checks"]}
    assert by_name["ollama"]["severity"] == "info"
    assert by_name["embedding_model"]["severity"] == "info"
