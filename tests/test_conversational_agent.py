from brain.conversational_agent import ConversationalAgent, _sources_from_output
from brain.llm import ChatResult, ModelCapabilities
from brain.tool_registry import ToolDefinition, ToolPermission, ToolRegistry


class FakeLLM:
    model = "fake"

    def __init__(self, responses, *, tool_calls=True, structured=True):
        self.responses = list(responses)
        self.capabilities = ModelCapabilities(
            "fake", "fake", True, tool_calls, structured, False)
        self.requests = []

    def model_capabilities(self, **_kwargs):
        return self.capabilities

    def chat(self, messages, **kwargs):
        self.requests.append((messages, kwargs))
        return self.responses.pop(0)

    def chat_stream(self, messages, **kwargs):
        raise AssertionError("streaming is not used by this test")


def build_registry(handler):
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        "memory.search", "Search saved information.",
        {"type": "object", "properties": {"query": {"type": "string"}},
         "required": ["query"], "additionalProperties": False},
        ToolPermission.READ_ONLY, handler, 1,
        {"type": "object", "required": ["result"]}))
    return registry


def test_native_tool_call_is_validated_bounded_and_summarized():
    calls = []
    llm = FakeLLM([
        ChatResult("", "", 0, 0, tool_calls=[{
            "function": {"name": "memory.search", "arguments": {"query": "trip"}}
        }]),
        ChatResult("Your saved note says you plan to travel.", "", 10, 20),
    ])
    agent = ConversationalAgent(
        llm, build_registry(lambda args: calls.append(args) or {"result": "Travel plan"}))

    reply = agent.run([{"role": "user", "content": "What did I save about my trip?"}],
                      ("memory.search",))

    assert reply.answer == "Your saved note says you plan to travel."
    assert reply.calls == ("memory.search",)
    assert calls == [{"query": "trip"}]
    assert llm.requests[0][1]["tools"][0]["function"]["name"] == "memory.search"
    assert llm.requests[-1][0][-1]["role"] == "tool"


def test_structured_fallback_works_when_native_tool_calls_are_unavailable():
    llm = FakeLLM([
        ChatResult('{"final_answer":"","tool_calls":[{"name":"memory.search",'
                   '"arguments":{"query":"meeting"}}]}', "", 8, 20),
        ChatResult('{"final_answer":"Your saved note mentions a meeting.","tool_calls":[]}',
                   "", 12, 20),
    ], tool_calls=False, structured=True)
    agent = ConversationalAgent(
        llm, build_registry(lambda _args: {"result": "Meeting at 3 PM"}))

    reply = agent.run([{"role": "user", "content": "What did I save about the meeting?"}],
                      ("memory.search",))

    assert reply.answer == "Your saved note mentions a meeting."
    assert reply.calls == ("memory.search",)
    assert "format" in llm.requests[0][1]
    assert "tools" not in llm.requests[0][1]


def test_rejects_non_read_only_tools_and_invalid_arguments():
    llm = FakeLLM([
        ChatResult("", "", 0, 0, tool_calls=[{
            "function": {"name": "memory.search", "arguments": {"unknown": "value"}}
        }]),
        ChatResult("I could not find a valid result.", "", 8, 20),
    ])
    registry = build_registry(lambda _args: {"result": "should not run"})
    registry.register(ToolDefinition(
        "browser.write", "Open a page.", {"type": "object"},
        ToolPermission.LOCAL_WRITE, lambda _args: {}, 1, {"type": "object"}))
    agent = ConversationalAgent(llm, registry)

    reply = agent.run([{"role": "user", "content": "Search my memory."}],
                      ("memory.search", "browser.write"))

    assert reply is None
    assert [tool["function"]["name"] for tool in llm.requests[0][1]["tools"]] == [
        "memory.search"]


def test_returns_none_when_model_supports_neither_tool_interface():
    llm = FakeLLM([], tool_calls=False, structured=False)
    agent = ConversationalAgent(llm, build_registry(lambda _args: {"result": "x"}))

    assert agent.run([{"role": "user", "content": "Search my memory."}],
                     ("memory.search",)) is None


def test_web_tool_sources_preserve_retrieved_evidence_excerpts():
    assert _sources_from_output("web.research", {
        "citations": [{"title": "Docs", "url": "https://example.org/docs",
                       "snippet": "The excerpt used for the research summary."}],
    }) == [{"file": "Docs",
            "snippet": "The excerpt used for the research summary.",
            "score": 0.0}]
