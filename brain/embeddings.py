"""Embedding-provider construction shared by indexing and query-time search."""

import asyncio
import time

from brain.config import Settings
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.bridge.pydantic import Field

_SIE_MODEL_LOAD_WAIT_S = 20 * 60


def _retry_after_seconds(response) -> float | None:
    if response.status_code != 503:
        return None
    value = response.headers.get("Retry-After")
    try:
        return max(0.0, float(value)) if value is not None else None
    except ValueError:
        return None


class _SIEOpenAIEmbedding(BaseEmbedding):
    base_url: str = Field(description="SIE server URL")

    def _request(self, inputs: list[str]) -> list[list[float]]:
        import httpx

        url = f"{self.base_url.rstrip('/')}/v1/embeddings"
        payload = {"model": self.model_name, "input": inputs}
        deadline = time.monotonic() + _SIE_MODEL_LOAD_WAIT_S
        try:
            while True:
                response = httpx.post(url, json=payload, timeout=180.0)
                retry_after = _retry_after_seconds(response)
                remaining = deadline - time.monotonic()
                if retry_after is None or remaining <= 0:
                    break
                time.sleep(min(retry_after, remaining))
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ConnectionError(
                f"SIE embeddings request failed at {self.base_url}: {exc}"
            ) from exc
        data = response.json().get("data")
        if not isinstance(data, list) or len(data) != len(inputs):
            raise ValueError("SIE returned an unexpected embeddings response")
        data.sort(key=lambda item: item.get("index", 0))
        return [item["embedding"] for item in data]

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._request([query])[0]

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._request([text])[0]

    def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return self._request(texts)

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return (await self._arequest([query]))[0]

    async def _aget_text_embedding(self, text: str) -> list[float]:
        return (await self._arequest([text]))[0]

    async def _aget_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return await self._arequest(texts)

    async def _arequest(self, inputs: list[str]) -> list[list[float]]:
        import httpx

        url = f"{self.base_url.rstrip('/')}/v1/embeddings"
        payload = {"model": self.model_name, "input": inputs}
        deadline = time.monotonic() + _SIE_MODEL_LOAD_WAIT_S
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                while True:
                    response = await client.post(url, json=payload)
                    retry_after = _retry_after_seconds(response)
                    remaining = deadline - time.monotonic()
                    if retry_after is None or remaining <= 0:
                        break
                    await asyncio.sleep(min(retry_after, remaining))
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ConnectionError(
                f"SIE embeddings request failed at {self.base_url}: {exc}"
            ) from exc
        data = response.json().get("data")
        if not isinstance(data, list) or len(data) != len(inputs):
            raise ValueError("SIE returned an unexpected embeddings response")
        data.sort(key=lambda item: item.get("index", 0))
        return [item["embedding"] for item in data]


def create_embedding(settings: Settings):
    """Build the configured LlamaIndex embedding model."""
    if settings.embed_backend == "sie":
        return _SIEOpenAIEmbedding(
            model_name=settings.embed_model,
            base_url=settings.sie_url,
        )

    from llama_index.embeddings.ollama import OllamaEmbedding

    return OllamaEmbedding(
        model_name=settings.embed_model,
        base_url=settings.ollama_host,
    )
