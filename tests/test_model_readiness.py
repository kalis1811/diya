from types import SimpleNamespace

from types import SimpleNamespace

import httpx

from brain.config import Settings
from brain.model_readiness import check_runtime_models


def _response(models, status=200):
    return SimpleNamespace(status_code=status,
                           json=lambda: {"models": [{"name": name} for name in models]})


def test_ollama_backend_checks_chat_and_embedding_models_from_ollama():
    settings = Settings(llm_model="nemotron:latest", embed_model="qwen:latest")
    requested = []

    def get(url, timeout):
        requested.append(url)
        assert timeout == 3.0
        return _response(["nemotron:latest", "qwen:latest"])

    chat, embeddings = check_runtime_models(settings, http_get=get)
    assert requested == ["http://localhost:11434/api/tags"]
    assert chat.ready and embeddings.ready


def test_sie_backend_checks_embedding_model_from_sie_model_list():
    settings = Settings(
        llm_model="nemotron:latest", embed_backend="sie",
        embed_model="sentence-transformers/all-MiniLM-L6-v2",
        sie_url="http://127.0.0.1:8080",
    )
    requested = []

    def get(url, timeout):
        requested.append(url)
        if url.endswith("/api/tags"):
            return _response(["nemotron:latest"])
        return _response(["sentence-transformers/all-MiniLM-L6-v2"])

    chat, embeddings = check_runtime_models(settings, http_get=get)
    assert requested == [
        "http://localhost:11434/api/tags",
        "http://127.0.0.1:8080/v1/models",
    ]
    assert chat.ready and embeddings.ready


def test_sie_backend_does_not_require_embedding_model_in_ollama():
    settings = Settings(llm_model="nemotron:latest", embed_backend="sie",
                        embed_model="sentence-transformers/all-MiniLM-L6-v2")

    def get(url, timeout):
        if url.endswith("/api/tags"):
            return _response(["nemotron:latest"])
        raise httpx.ConnectError("SIE unavailable")

    chat, embeddings = check_runtime_models(settings, http_get=get)
    assert chat.ready
    assert not embeddings.ready
    assert embeddings.service == "SIE (localhost)"
    assert embeddings.error_type == "ConnectError"


def test_unknown_embedding_backend_is_not_reported_ready():
    settings = SimpleNamespace(
        ollama_host="http://localhost:11434", llm_model="nemotron:latest",
        embed_backend="remote", embed_model="remote-model", sie_url="http://localhost:8080",
    )
    chat, embeddings = check_runtime_models(settings, http_get=lambda *_args, **_kwargs: _response([]))
    assert not chat.ready
    assert not embeddings.ready
    assert embeddings.error_type == "UnsupportedBackend"
