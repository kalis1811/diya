"""Check the configured local Ollama models before starting the app."""
from __future__ import annotations

import sys
import time

from brain.config import get_settings
from brain.model_readiness import check_runtime_models


def main() -> int:
    settings = get_settings()
    chat, embeddings = check_runtime_models(settings)
    if settings.embed_backend.casefold() == "sie":
        # The Windows launcher starts SIE immediately before this check.
        # Allow its HTTP service time to become ready without loading a model.
        for _ in range(15):
            if not chat.ready or embeddings.service_reachable:
                break
            time.sleep(2)
            chat, embeddings = check_runtime_models(settings)
    if not chat.service_reachable:
        detail = f"HTTP {chat.status_code}" if chat.status_code is not None else chat.error_type
        print(f"Could not contact {chat.service}: {detail or 'unknown error'}.")
        print("Start Ollama and check BRAIN_OLLAMA_HOST.")
        return 1
    if not chat.model_installed:
        print(f"The configured chat model is missing: ollama pull {settings.llm_model}")
        return 1
    if not embeddings.service_reachable:
        detail = f"HTTP {embeddings.status_code}" if embeddings.status_code is not None else embeddings.error_type
        print(f"Could not contact {embeddings.service}: {detail or 'unknown error'}.")
        print("Start the configured embedding service and check its URL.")
        return 1
    if not embeddings.model_installed:
        print(f"Embedding model '{settings.embed_model}' was not listed by {embeddings.service}.")
        return 1
    print(f"Chat is ready: {settings.llm_model} through Ollama.")
    print(f"Embeddings are ready: {settings.embed_model} through {settings.embed_backend}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
