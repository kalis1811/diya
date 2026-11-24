import threading
import time

import pytest

from brain.tool_registry import (ToolDefinition, ToolError, ToolPermission, ToolRegistry,
                                 build_app_tool_registry)


def _read_tool(handler, timeout=5):
    return ToolDefinition(
        "read", "read test", {"type": "object"}, ToolPermission.READ_ONLY,
        handler, timeout, {"type": "object", "required": ["value"]})


def test_tool_schema_permission_and_handler_are_enforced():
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        "read", "read test", {"type": "object", "properties": {"q": {"type": "string"}},
                               "required": ["q"], "additionalProperties": False},
        ToolPermission.READ_ONLY, lambda args: {"value": args["q"]}, 1,
        {"type": "object", "required": ["value"]}))
    assert registry.execute("read", {"q": "hello"}) == {"value": "hello"}
    with pytest.raises(PermissionError):
        registry.execute("read", {"q": "hello"}, max_permission=ToolPermission.READ_ONLY - 1)
    with pytest.raises(ToolError, match="missing"):
        registry.execute("read", {})


def test_tool_handler_failure_is_reported():
    registry = ToolRegistry()
    registry.register(ToolDefinition("bad", "fails", {"type": "object"},
        ToolPermission.READ_ONLY, lambda _args: 1 / 0, 1, {"type": "object"}))
    with pytest.raises(ToolError, match="failed"):
        registry.execute("bad", {})


def test_concurrent_calls_to_a_tool_both_run():
    barrier = threading.Barrier(2)

    def handler(_args):
        barrier.wait(timeout=2)
        return {"value": "observed"}

    registry = ToolRegistry()
    registry.register(_read_tool(handler))
    errors = []

    def call():
        try:
            registry.execute("read", {})
        except ToolError as exc:
            errors.append(exc)

    threads = [threading.Thread(target=call) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not any(thread.is_alive() for thread in threads)
    assert errors == [], f"concurrent calls failed: {errors}"


def test_tool_call_after_timeout_is_refused_until_the_handler_finishes():
    release = threading.Event()

    def handler(_args):
        release.wait(5)
        return {"value": "late"}

    registry = ToolRegistry()
    registry.register(_read_tool(handler, timeout=0.2))
    with pytest.raises(ToolError, match="exceeded its 0.2s timeout"):
        registry.execute("read", {})
    with pytest.raises(ToolError, match="still running after an earlier timeout"):
        registry.execute("read", {})
    release.set()
    deadline = time.time() + 5
    while True:
        try:
            assert registry.execute("read", {}) == {"value": "late"}
            break
        except ToolError as exc:
            assert "still running" in str(exc), str(exc)
            assert time.time() < deadline, "the run guard never cleared"
            time.sleep(0.05)


def test_app_registry_reuses_existing_integrations_and_project_scope():
    class Gmail:
        def search(self, query, limit):
            return [{"query": query, "limit": limit}]

        def calendar_events(self, days, limit):
            return [{"days": days, "limit": limit}]

    registry = build_app_tool_registry(
        browser_handler=lambda _request: "opened",
        gmail=Gmail(), news_handler=lambda query: f"news for {query}")
    names = {tool.name for tool in registry.list()}
    assert {"gmail.search", "calendar.list_events", "project.search",
            "project.read", "project.inventory", "project.chat_flow"} <= names
    assert registry.execute("gmail.search", {"query": "from:me"})["messages"][0]["query"] == "from:me"
    with pytest.raises(ToolError):
        registry.execute("project.read", {"path": "../../.env"})
