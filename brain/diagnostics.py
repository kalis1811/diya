"""Read-only diagnostics for the local Diya runtime."""
from __future__ import annotations

from importlib.util import find_spec

from brain.model_readiness import check_runtime_models


def _check(component: str, severity: str, evidence: str, remediation: str = "") -> dict:
    return {"component": component, "severity": severity,
            "evidence": evidence, "remediation": remediation}


def collect_diagnostics(settings, *, tts_status: str | None,
                        stt_status: str | None, recent_log=None,
                        http_get=None) -> dict:
    """Inspect local readiness without starting models, audio devices, or tools."""
    checks = [
        _check("backend", "info", "The diagnostics endpoint is responding."),
        _check("configuration", "info",
               "Application settings loaded and passed startup validation."),
    ]

    model_statuses = check_runtime_models(settings, http_get=http_get)
    chat, embeddings = model_statuses
    if chat.service_reachable and chat.model_installed:
        checks.append(_check("ollama", "info",
                             f"{chat.service} is available; configured chat model is installed."))
    elif chat.service_reachable:
        checks.append(_check(
            "ollama", "warning",
            f"{chat.service} is available, but chat model '{chat.model}' was not listed.",
            "Pull or select the configured chat model, then retry."))
    else:
        detail = (f"HTTP {chat.status_code}" if chat.status_code is not None
                  else chat.error_type or "unknown error")
        checks.append(_check("ollama", "error",
                             f"Could not query {chat.service}: {detail}.",
                             "Start Ollama and check BRAIN_OLLAMA_HOST."))

    if embeddings.service_reachable and embeddings.model_installed:
        checks.append(_check("embedding_model", "info",
                             f"{embeddings.service} is available; configured embedding model is listed."))
    elif embeddings.service_reachable:
        checks.append(_check(
            "embedding_model", "warning",
            f"{embeddings.service} is available, but embedding model '{embeddings.model}' was not listed.",
            "Select or configure the embedding model, then retry."))
    else:
        detail = (f"HTTP {embeddings.status_code}" if embeddings.status_code is not None
                  else embeddings.error_type or "unknown error")
        remediation = ("Start SIE and check BRAIN_SIE_URL." if settings.embed_backend == "sie"
                       else "Check BRAIN_EMBED_BACKEND and the configured embedding service.")
        checks.append(_check("embedding_model", "error",
                             f"Could not query {embeddings.service}: {detail}.", remediation))

    for component, status, dependency in (
            ("speech_recognition", stt_status, "vosk"),
            ("text_to_speech", tts_status, None)):
        if status == "ready":
            checks.append(_check(component, "info", "Engine was discovered at startup."))
        elif status == "off":
            checks.append(_check(component, "warning", "Voice component is disabled.",
                                 "Set BRAIN_STT_ENGINE or BRAIN_TTS_ENGINE to auto to enable it."))
        else:
            checks.append(_check(component, "warning",
                                 status or "Voice engine was not initialized.",
                                 "Install the local voice assets and check the voice settings."))
        if dependency and find_spec(dependency) is None:
            checks.append(_check(component, "error",
                                 f"Python dependency '{dependency}' is not installed.",
                                 "Install the project dependencies with uv sync."))

    checks.extend([
        _check("audio_devices", "info",
               "The backend does not probe devices; browser microphone access is checked only when listening starts, and output uses browser playback.",
               "Allow microphone access in the browser and check Windows audio devices if capture or playback fails."),
        _check("mcp", "info",
               "MCP is opened only on selected request paths; no persistent connection status is exposed."),
        _check("test_suite", "info",
               "No test result is recorded by the running application."),
    ])

    entries = (recent_log or [])[-10:]
    failures = [entry for entry in entries
                if str(entry.get("category", "")).casefold() in
                {"error", "exception", "runtime_error", "indexing_failed"}]
    if failures:
        checks.append(_check(
            "recent_exceptions", "warning",
            f"{len(failures)} recent operational failure log entr{'y' if len(failures) == 1 else 'ies'} found.",
            "Review the application activity log for details."))
    else:
        checks.append(_check("recent_exceptions", "info",
                             "No recent operational failure entries were found."))

    return {"checks": checks,
            "summary": {"total": len(checks),
                        "errors": sum(item["severity"] == "error" for item in checks),
                        "warnings": sum(item["severity"] == "warning" for item in checks)}}
