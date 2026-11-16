import json

import httpx

from brain.config import Settings
from brain.llm import ModelCapabilities, create_llm_provider
from brain.ollama_client import OllamaClient


def test_provider_factory_defaults_to_ollama():
    provider = create_llm_provider(Settings())
    assert isinstance(provider, OllamaClient)


def test_capabilities_are_detected_from_model_metadata():
    def handler(request):
        assert request.url.path == "/api/show"
        return httpx.Response(200, json={"capabilities": ["completion", "tools"]})

    client = OllamaClient("http://fake", "model", transport=httpx.MockTransport(handler))
    result = client.model_capabilities()
    assert result.tool_calls is True
    assert result.thinking is None
    assert result.streaming is True


def test_chat_accepts_tools_and_structured_output():
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}}
    tool = {"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}

    def handler(request):
        body = json.loads(request.content)
        assert body["format"] == schema
        assert body["tools"] == [tool]
        return httpx.Response(200, json={"message": {
            "content": "", "tool_calls": [{"function": {"name": "lookup"}}]}})

    client = OllamaClient("http://fake", "model", transport=httpx.MockTransport(handler))
    result = client.chat([], tools=[tool], format=schema)
    assert result.tool_calls == [{"function": {"name": "lookup"}}]


def test_chat_retries_transient_status():
    calls = []

    def handler(_request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"message": {"content": "ok"}})

    client = OllamaClient("http://fake", "model", transport=httpx.MockTransport(handler),
                          sleeper=lambda _seconds: None)
    assert client.chat([]).text == "ok"
    assert len(calls) == 2


def test_capability_contract_unknown_values_are_not_assumed():
    caps = ModelCapabilities("ollama", "m", True, None, True, None)
    assert caps.tool_calls is None and caps.thinking is None
