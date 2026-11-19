"""Provider-neutral contracts for chat models used by Diya."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


class LLMError(RuntimeError):
    """A model-provider request failed or returned an invalid response."""


class LLMUnavailable(LLMError):
    """The configured model provider could not be reached."""


@dataclass
class ChatResult:
    text: str
    thinking: str
    eval_count: int
    tok_per_s: float
    tool_calls: list[dict] | None = None


@dataclass(frozen=True)
class ModelCapabilities:
    provider: str
    model: str
    streaming: bool | None
    tool_calls: bool | None
    structured_output: bool | None
    thinking: bool | None
    advertised: tuple[str, ...] = ()
    discovery_error: str | None = None


StructuredFormat = str | dict[str, Any]


@runtime_checkable
class LLMProvider(Protocol):
    """The model operations consumed by chat, RAG, and integration code."""

    model: str

    def model_capabilities(self, *, refresh: bool = False) -> ModelCapabilities: ...

    def chat(
        self,
        messages: list[dict],
        *,
        think: bool = False,
        max_tokens: int | None = None,
        keep_alive: str = "30m",
        tools: list[dict] | None = None,
        format: StructuredFormat | None = None,
    ) -> ChatResult: ...

    def chat_stream(
        self,
        messages: list[dict],
        *,
        think: bool = False,
        max_tokens: int | None = None,
        keep_alive: str = "30m",
        tools: list[dict] | None = None,
        format: StructuredFormat | None = None,
    ) -> Iterator[str]: ...


def create_llm_provider(settings) -> LLMProvider:
    """Construct the configured provider while retaining Ollama as the default."""
    provider = settings.llm_provider.casefold()
    if provider == "ollama":
        from brain.ollama_client import OllamaClient

        return OllamaClient(
            settings.ollama_host,
            settings.llm_model,
            num_gpu=settings.ollama_num_gpu,
            num_ctx=settings.ollama_num_ctx,
        )
    raise ValueError(f"Unsupported BRAIN_LLM_PROVIDER: {settings.llm_provider}")
