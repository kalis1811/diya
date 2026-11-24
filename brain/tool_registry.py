"""Typed, permission-aware registry for the explicit capabilities Diya exposes."""
from __future__ import annotations

from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from enum import IntEnum
from threading import Lock
from typing import Any, Callable


class ToolPermission(IntEnum):
    READ_ONLY = 0
    LOCAL_WRITE = 1
    EXTERNAL_WRITE = 2


class ToolError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class _RunGuard:
    lock: Lock = field(default_factory=Lock)
    abandoned: bool = False


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: dict[str, Any]
    permission: ToolPermission
    handler: Callable[[dict[str, Any]], Any]
    timeout_seconds: float
    output_schema: dict[str, Any]
    parallel_safe: bool = True
    idempotent: bool = True
    retry_attempts: int = 1
    _guard: _RunGuard = field(default_factory=_RunGuard, compare=False, repr=False)

    def validate_arguments(self, arguments: dict[str, Any]) -> None:
        _validate_object(arguments, self.input_schema, "input")

    def validate_output(self, output: Any) -> None:
        _validate_object(output, self.output_schema, "output")

    def execute(self, arguments: dict[str, Any]) -> Any:
        self.validate_arguments(arguments)
        with self._guard.lock:
            if self._guard.abandoned:
                raise ToolError(
                    f"{self.name} is still running after an earlier timeout; "
                    "Diya did not start a second copy.")
        executor = None
        future = None
        try:
            executor = ThreadPoolExecutor(max_workers=1)
            future = executor.submit(self.handler, arguments)
            try:
                result = future.result(timeout=self.timeout_seconds)
            except FutureTimeout as exc:
                if future.done():
                    result = future.result()
                else:
                    self._mark_abandoned(future)
                    raise ToolError(
                        f"{self.name} exceeded its {self.timeout_seconds:g}s timeout. "
                        "The handler may still be running; automatic retry is disabled.",
                        retryable=False) from exc
        except ToolError:
            raise
        except Exception as exc:
            transient = type(exc).__name__ in {
                "TimeoutException", "TimeoutError", "ReadTimeout", "ConnectError",
                "ConnectionError", "RemoteProtocolError",
            }
            retryable = transient and self.idempotent and self.permission is ToolPermission.READ_ONLY
            raise ToolError(f"{self.name} failed: {exc}", retryable=retryable) from exc
        finally:
            if executor is not None:
                executor.shutdown(wait=False, cancel_futures=True)
        self.validate_output(result)
        return result

    def _mark_abandoned(self, future) -> None:
        with self._guard.lock:
            self._guard.abandoned = True
        future.cancel()
        future.add_done_callback(self._clear_abandoned)

    def _clear_abandoned(self, _future) -> None:
        with self._guard.lock:
            self._guard.abandoned = False


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        if tool.timeout_seconds <= 0:
            raise ValueError("tool timeout must be positive")
        if tool.retry_attempts < 0 or tool.retry_attempts > 3:
            raise ValueError("tool retry_attempts must be between 0 and 3")
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolDefinition:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ToolError(f"unknown tool: {name}") from exc

    def list(self) -> tuple[ToolDefinition, ...]:
        return tuple(self._tools.values())

    def execute(self, name: str, arguments: dict[str, Any], *,
                max_permission: ToolPermission = ToolPermission.READ_ONLY) -> Any:
        tool = self.get(name)
        if tool.permission > max_permission:
            raise PermissionError(f"tool {name} requires {tool.permission.name.lower()} permission")
        return tool.execute(arguments)


def _validate_object(value: Any, schema: dict[str, Any], label: str) -> None:
    expected_type = schema.get("type")
    valid = {
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "null": lambda v: v is None,
    }
    if expected_type in valid and not valid[expected_type](value):
        raise ToolError(f"{label} must be {expected_type}")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError(f"{label} is outside the allowed values")
    if expected_type == "string":
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", 1_000_000):
            raise ToolError(f"{label} length is outside the allowed range")
    if expected_type in {"integer", "number"}:
        if value < schema.get("minimum", float("-inf")) or value > schema.get("maximum", float("inf")):
            raise ToolError(f"{label} is outside the allowed range")
    if expected_type == "array":
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", 1_000_000):
            raise ToolError(f"{label} length is outside the allowed range")
        item_schema = schema.get("items", {})
        for index, item in enumerate(value):
            _validate_object(item, item_schema, f"{label}[{index}]")
    if expected_type != "object":
        return
    required = schema.get("required", [])
    missing = [key for key in required if key not in value]
    if missing:
        raise ToolError(f"{label} missing required fields: {', '.join(missing)}")
    properties = schema.get("properties", {})
    additional = schema.get("additionalProperties", True)
    if not additional and set(value) - set(properties):
        raise ToolError(f"{label} contains unsupported fields")
    for key, item in value.items():
        if key in properties:
            _validate_object(item, properties[key], f"{label}.{key}")


def build_app_tool_registry(*, browser_handler, gmail, news_handler,
                            research_handler=None, memory_handler=None,
                            knowledge_handler=None, sentinel=None) -> ToolRegistry:
    """Register only existing app integrations; no generic network or shell tool."""
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        "browser.open_allowlisted", "Open a supported website or search page.",
        {"type": "object", "properties": {"request": {"type": "string"}},
         "required": ["request"], "additionalProperties": False},
        ToolPermission.LOCAL_WRITE, lambda args: {"result": browser_handler(args["request"]) or "no supported action"},
        10, {"type": "object", "required": ["result"]}, parallel_safe=False))
    registry.register(ToolDefinition(
        "news.search", "Search the configured news service.",
        {"type": "object", "properties": {"query": {"type": "string"}},
         "required": ["query"], "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: {"result": news_handler(args["query"]) or "no result"},
        20, {"type": "object", "required": ["result"]}))
    registry.register(ToolDefinition(
        "gmail.search", "Search connected Gmail messages.",
        {"type": "object", "properties": {"query": {"type": "string"}},
         "required": ["query"], "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: {"messages": gmail.search(args["query"], 10)},
        20, {"type": "object", "required": ["messages"]}))
    registry.register(ToolDefinition(
        "calendar.list_events", "Read upcoming connected calendar events.",
        {"type": "object", "properties": {"days": {"type": "integer"}},
         "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: {"events": gmail.calendar_events(days=args.get("days", 7), limit=50)},
        20, {"type": "object", "required": ["events"]}))
    if research_handler is not None:
        registry.register(ToolDefinition(
            "web.research", "Search approved web providers, retrieve pages, and return cited findings.",
            {"type": "object", "properties": {"query": {"type": "string"},
             "limit": {"type": "integer"}}, "required": ["query"],
             "additionalProperties": False},
            ToolPermission.READ_ONLY,
            lambda args: research_handler(args["query"], args.get("limit", 5)),
            90, {"type": "object", "required": ["summary", "citations"]},
            parallel_safe=False, idempotent=True, retry_attempts=1))
    if memory_handler is not None:
        registry.register(ToolDefinition(
            "memory.search", "Search user-saved memories relevant to a query.",
            {"type": "object", "properties": {"query": {"type": "string"},
             "limit": {"type": "integer"}}, "required": ["query"],
             "additionalProperties": False},
            ToolPermission.READ_ONLY,
            lambda args: {"memories": memory_handler(args["query"], args.get("limit", 8))},
            20, {"type": "object", "required": ["memories"]}))
    if knowledge_handler is not None:
        registry.register(ToolDefinition(
            "knowledge.search", "Search Diya's local hybrid RAG index.",
            {"type": "object", "properties": {"query": {"type": "string"},
             "limit": {"type": "integer"}}, "required": ["query"],
             "additionalProperties": False},
            ToolPermission.READ_ONLY,
            lambda args: knowledge_handler(args["query"], args.get("limit", 5)),
            30, {"type": "object", "required": ["sources", "supported"]}))
    from brain.project_mcp_server import (
        build_project_inventory, inspect_project_chat_flow,
        read_project_file, search_project,
    )
    registry.register(ToolDefinition(
        "project.search", "Search Diya's allow-listed source and documentation files.",
        {"type": "object", "properties": {
            "query": {"type": "string"}, "max_results": {"type": "integer"}},
         "required": ["query"], "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: search_project(args["query"], args.get("max_results", 8)),
        10, {"type": "object", "required": ["matches"]}))
    registry.register(ToolDefinition(
        "project.read", "Read a source file from Diya's allow-listed project scope.",
        {"type": "object", "properties": {
            "path": {"type": "string"}, "start_line": {"type": "integer"},
            "end_line": {"type": "integer"}},
         "required": ["path"], "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: read_project_file(args["path"], args.get("start_line", 1),
                                       args.get("end_line", 180)),
        10, {"type": "object", "required": ["path", "content"]}))
    registry.register(ToolDefinition(
        "project.inventory", "List an inventory of allow-listed Diya project files.",
        {"type": "object", "properties": {"max_files": {"type": "integer"}},
         "additionalProperties": False},
        ToolPermission.READ_ONLY,
        lambda args: build_project_inventory(args.get("max_files", 40)),
        15, {"type": "object", "required": ["files"]}))
    registry.register(ToolDefinition(
        "project.chat_flow", "Inspect Diya's precomputed request-flow summary.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        ToolPermission.READ_ONLY, lambda _args: inspect_project_chat_flow(),
        10, {"type": "object"}))
    if sentinel is not None:
        from brain.sentinel.tools import register_sentinel_tools
        register_sentinel_tools(registry, sentinel)
    return registry
