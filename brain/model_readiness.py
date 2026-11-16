"""Read-only checks for the configured local chat and embedding models."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class ModelAvailability:
    service: str
    model: str
    service_reachable: bool
    model_installed: bool
    error_type: str | None = None
    status_code: int | None = None

    @property
    def ready(self) -> bool:
        return self.service_reachable and self.model_installed


def _model_names(response) -> set[str]:
    if response.status_code != 200:
        raise _StatusError(response.status_code)
    payload = response.json()
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        raise ValueError("model list is missing")
    return {
        str(item.get("name") or item.get("id"))
        for item in models
        if isinstance(item, dict) and (item.get("name") or item.get("id"))
    }


class _StatusError(ValueError):
    def __init__(self, status_code: int):
        self.status_code = status_code
        super().__init__(f"HTTP {status_code}")


def _matches(model: str, installed: set[str]) -> bool:
    return any(name == model or name.split(":", 1)[0] == model
               or model.startswith(name + ":") for name in installed)


def check_runtime_models(settings, *, http_get=None) -> tuple[ModelAvailability, ...]:
    """Check installed model metadata without loading or running a model."""
    get = http_get or httpx.get
    ollama_base = settings.ollama_host.rstrip("/")
    ollama_host = urlsplit(ollama_base).hostname or "configured Ollama host"
    try:
        response = get(f"{ollama_base}/api/tags", timeout=3.0)
        ollama_models = _model_names(response)
        ollama_error = None
        ollama_status = None
    except _StatusError as exc:
        ollama_models = set()
        ollama_error = None
        ollama_status = exc.status_code
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
        ollama_models = set()
        ollama_error = type(exc).__name__
        ollama_status = None

    chat = ModelAvailability(
        service=f"Ollama ({ollama_host})", model=settings.llm_model,
        service_reachable=ollama_error is None and ollama_status is None,
        model_installed=_matches(settings.llm_model, ollama_models),
        error_type=ollama_error, status_code=ollama_status,
    )

    backend = settings.embed_backend.casefold()
    if backend == "ollama":
        embeddings = ModelAvailability(
            service=f"Ollama ({ollama_host})", model=settings.embed_model,
            service_reachable=chat.service_reachable,
            model_installed=_matches(settings.embed_model, ollama_models),
            error_type=ollama_error, status_code=ollama_status,
        )
    elif backend == "sie":
        sie_base = settings.sie_url.rstrip("/")
        sie_host = urlsplit(sie_base).hostname or "configured SIE host"
        try:
            response = get(f"{sie_base}/v1/models", timeout=3.0)
            sie_models = _model_names(response)
            embeddings = ModelAvailability(
                service=f"SIE ({sie_host})", model=settings.embed_model,
                service_reachable=True,
                model_installed=_matches(settings.embed_model, sie_models),
            )
        except _StatusError as exc:
            embeddings = ModelAvailability(
                service=f"SIE ({sie_host})", model=settings.embed_model,
                service_reachable=False, model_installed=False,
                status_code=exc.status_code,
            )
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            embeddings = ModelAvailability(
                service=f"SIE ({sie_host})", model=settings.embed_model,
                service_reachable=False, model_installed=False,
                error_type=type(exc).__name__,
            )
    else:
        embeddings = ModelAvailability(
            service=f"unsupported embedding backend '{backend}'",
            model=settings.embed_model, service_reachable=False,
            model_installed=False, error_type="UnsupportedBackend",
        )
    return chat, embeddings
