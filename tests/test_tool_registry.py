import pytest

from brain.tool_registry import (ToolDefinition, ToolError, ToolPermission, ToolRegistry,
                                 build_app_tool_registry)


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
