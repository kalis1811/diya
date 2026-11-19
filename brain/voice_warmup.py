"""Preload local speech models so the first demo turn is not the slowest."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def warm_chat_model(client, keep_alive: str) -> str:
    """Load the chat model into memory so the first turn is not a cold start."""
    try:
        client.chat(
            [{"role": "user", "content": "Reply with OK."}],
            max_tokens=1, keep_alive=keep_alive)
        return "ready"
    except Exception as exc:
        detail = f"failed: {type(exc).__name__}: {exc}"
        logger.warning("LLM preload failed: %s", detail)
        return detail


def warm_voice_engines(stt=None, tts=None) -> dict[str, str]:
    """Load each engine's model once. Failures are reported, never raised."""
    report: dict[str, str] = {}
    for name, engine in (("stt", stt), ("tts", tts)):
        if engine is None:
            continue
        warm = getattr(engine, "warm_up", None)
        if warm is None:
            report[name] = "no warm_up"
            continue
        try:
            warm()
            report[name] = "ready"
        except Exception as exc:
            report[name] = f"failed: {type(exc).__name__}: {exc}"
            logger.warning("%s warm-up failed: %s", name.upper(), report[name])
    return report
