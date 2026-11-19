import json
from collections.abc import Iterator
import time
from dataclasses import replace
from threading import Lock

import httpx

from brain.llm import ChatResult, LLMError, LLMUnavailable, ModelCapabilities, StructuredFormat


class OllamaError(LLMError):
    """Ollama returned an invalid or unsuccessful response."""


class OllamaDown(OllamaError, LLMUnavailable):
    """Ollama could not be reached."""


class OllamaClient:
    def __init__(self, base_url: str, model: str, timeout: float = 300.0,
                 transport: httpx.BaseTransport | None = None,
                 num_gpu: int | None = None, num_ctx: int | None = None,
                 retries: int = 2, sleeper=time.sleep):
        self._base = base_url.rstrip("/")
        self.model = model
        self._timeout = timeout
        self._transport = transport
        self._num_gpu = num_gpu
        self._num_ctx = num_ctx
        self._retries = max(0, retries)
        self._sleep = sleeper
        self._capability_cache: ModelCapabilities | None = None
        self._capability_cache_at = 0.0
        self._capability_lock = Lock()
        self._thinking_unsupported = False

    @staticmethod
    def _unsupported_thinking(response: httpx.Response) -> bool:
        return (response.status_code == 400
                and "does not support thinking" in response.text.casefold())

    def _mark_thinking_unsupported(self) -> None:
        self._thinking_unsupported = True
        with self._capability_lock:
            if self._capability_cache is not None:
                self._capability_cache = replace(self._capability_cache, thinking=False)

    def _client(self, timeout: float) -> httpx.Client:
        return httpx.Client(timeout=timeout, transport=self._transport)

    def model_capabilities(self, *, refresh: bool = False) -> ModelCapabilities:
        """Read model metadata without loading it; unknown means unsupported by default."""
        with self._capability_lock:
            if self._capability_cache is not None and not refresh:
                ttl = 5.0 if self._capability_cache.discovery_error else 300.0
                if time.monotonic() - self._capability_cache_at < ttl:
                    return self._capability_cache
            try:
                with self._client(5.0) as client:
                    response = client.post(f"{self._base}/api/show", json={"model": self.model})
                if response.status_code != 200:
                    raise OllamaError(f"Ollama /api/show returned {response.status_code}")
                data = response.json()
                advertised = tuple(data.get("capabilities") or ())
                thinking_metadata = data.get("thinking")
                if thinking_metadata is not None:
                    thinking = bool(thinking_metadata)
                elif "thinking" in advertised:
                    thinking = True
                elif "nemotron-3.5-bolt-e4b" in self.model.casefold():
                    # NVIDIA's official model card documents a thinking mode
                    # controlled through the chat template/runtime budget. Some
                    # Ollama builds do not yet surface it in /api/show.
                    thinking = True
                else:
                    thinking = None
                capabilities = ModelCapabilities(
                    provider="ollama", model=self.model, streaming=True,
                    tool_calls=("tools" in advertised) if "capabilities" in data else None,
                    structured_output=True,
                    thinking=thinking,
                    advertised=advertised,
                )
                if self._thinking_unsupported:
                    capabilities = replace(capabilities, thinking=False)
            except (httpx.HTTPError, ValueError, OllamaError) as exc:
                capabilities = ModelCapabilities(
                    provider="ollama", model=self.model, streaming=True,
                    tool_calls=None, structured_output=True, thinking=None,
                    discovery_error=str(exc),
                )
            self._capability_cache = capabilities
            self._capability_cache_at = time.monotonic()
            return capabilities

    def is_up(self) -> bool:
        try:
            with self._client(3.0) as c:
                return c.get(f"{self._base}/api/version").status_code == 200
        except httpx.HTTPError:
            return False

    def _payload(self, messages: list[dict], *, think: bool, max_tokens: int | None,
                 keep_alive: str, stream: bool, tools: list[dict] | None = None,
                 format: StructuredFormat | None = None) -> dict:
        payload = {"model": self.model, "messages": messages, "stream": stream,
                   "think": think, "keep_alive": keep_alive}
        options = {}
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        if self._num_gpu is not None:
            options["num_gpu"] = self._num_gpu
        if self._num_ctx is not None:
            options["num_ctx"] = self._num_ctx
        if options:
            payload["options"] = options
        if tools:
            payload["tools"] = tools
        if format is not None:
            payload["format"] = format
        return payload

    @staticmethod
    def _transient(status: int) -> bool:
        return status in {408, 425, 429, 500, 502, 503, 504}

    def chat(self, messages: list[dict], *, think: bool = False,
             max_tokens: int | None = None, keep_alive: str = "30m",
             tools: list[dict] | None = None,
             format: StructuredFormat | None = None) -> ChatResult:
        payload = self._payload(messages, think=think, max_tokens=max_tokens,
                                keep_alive=keep_alive, stream=False, tools=tools, format=format)
        for attempt in range(self._retries + 1):
            try:
                with self._client(self._timeout) as c:
                    r = c.post(f"{self._base}/api/chat", json=payload)
                    if think and self._unsupported_thinking(r):
                        self._mark_thinking_unsupported()
                        think = False
                        payload = self._payload(
                            messages, think=False, max_tokens=max_tokens,
                            keep_alive=keep_alive, stream=False, tools=tools, format=format)
                        r = c.post(f"{self._base}/api/chat", json=payload)
            except httpx.HTTPError as e:
                if attempt < self._retries:
                    self._sleep(0.2 * (2 ** attempt))
                    continue
                raise OllamaDown(f"Ollama unreachable at {self._base}: {e}") from e
            if self._transient(r.status_code) and attempt < self._retries:
                self._sleep(0.2 * (2 ** attempt))
                continue
            if r.status_code != 200:
                raise OllamaError(f"Ollama returned {r.status_code}: {r.text[:200]}")
            break
        try:
            d = r.json()
        except ValueError as e:
            raise OllamaError(f"malformed JSON from Ollama (chat): {e}") from e
        msg = d.get("message", {})
        count = d.get("eval_count", 0)
        dur = d.get("eval_duration", 0)
        text = msg.get("content", "")
        if not text.strip() and think:
            budget = max_tokens if max_tokens is not None else "default"
            detail = (
                "model returned no answer - thinking consumed the entire "
                f"{budget}-token budget; raise BRAIN_DEEP_THINK_MAX_TOKENS or retry"
            )
            raise OllamaError(detail)
        return ChatResult(
            text=text,
            thinking=d.get("thinking", "") or msg.get("thinking", "") or "",
            eval_count=count,
            tok_per_s=round(count / (dur / 1e9), 1) if dur else 0.0,
            tool_calls=msg.get("tool_calls") or None,
        )

    def chat_stream(self, messages: list[dict], *, think: bool = False,
                    max_tokens: int | None = None,
                    keep_alive: str = "30m", tools: list[dict] | None = None,
                    format: StructuredFormat | None = None) -> Iterator[str]:
        payload = self._payload(messages, think=think, max_tokens=max_tokens,
                                keep_alive=keep_alive, stream=True, tools=tools, format=format)
        answer_parts = []
        for attempt in range(self._retries + 1):
            fallback_to_non_thinking = False
            try:
                with self._client(self._timeout) as c:
                    with c.stream("POST", f"{self._base}/api/chat", json=payload) as r:
                        if self._transient(r.status_code) and attempt < self._retries:
                            self._sleep(0.2 * (2 ** attempt))
                            continue
                        if think and r.status_code == 400:
                            r.read()
                        if think and self._unsupported_thinking(r):
                            self._mark_thinking_unsupported()
                            fallback_to_non_thinking = True
                        elif r.status_code != 200:
                            raise OllamaError(f"Ollama returned {r.status_code}")
                        if not fallback_to_non_thinking:
                            for line in r.iter_lines():
                                if not line:
                                    continue
                                try:
                                    d = json.loads(line)
                                except ValueError as e:
                                    raise OllamaError(f"malformed line from Ollama stream: {line[:80]!r}") from e
                                delta = d.get("message", {}).get("content", "")
                                if delta:
                                    answer_parts.append(delta)
                                    yield delta
                                if d.get("done"):
                                    break
                if fallback_to_non_thinking:
                    yield from self.chat_stream(
                        messages, think=False, max_tokens=max_tokens,
                        keep_alive=keep_alive, tools=tools, format=format)
                    return
                break
            except httpx.HTTPError as e:
                if not answer_parts and attempt < self._retries:
                    self._sleep(0.2 * (2 ** attempt))
                    continue
                raise OllamaDown(f"Ollama unreachable at {self._base}: {e}") from e
        if not "".join(answer_parts).strip():
            raise OllamaError("Ollama finished without returning answer text")
