import pytest

from brain.agent_executor import AgentExecutor, PlannedToolCall
from brain.caretaker import AutonomyLevel, CaretakerLedger, Task, TaskStatus
from brain.tool_registry import ToolDefinition, ToolPermission, ToolRegistry


def setup(path, autonomy):
    ledger = CaretakerLedger(path)
    task = ledger.create_task(Task("read news", "search only", ("s1",), autonomy,
        execution_plan=({"step_id": "s1", "tool_name": "news.search",
                         "arguments": {}, "consequential": False},)))
    registry = ToolRegistry()
    registry.register(ToolDefinition("news.search", "search", {"type": "object"},
        ToolPermission.READ_ONLY, lambda _args: {"headline": "real result"}, 1,
        {"type": "object", "required": ["headline"]}))
    return ledger, task, registry


def test_execution_records_actual_tool_evidence_before_completion(tmp_path):
    ledger, task, registry = setup(tmp_path / "tasks.json", AutonomyLevel.ROUTINE)
    executor = AgentExecutor(ledger, registry, AutonomyLevel.SUPERVISED)
    result = executor.execute(task.task_id)
    saved = ledger.get_task(task.task_id)
    assert result["status"] == "completed"
    assert saved.status is TaskStatus.COMPLETED
    assert "real result" in saved.verification_evidence[0]


def test_execution_requires_permission_and_plan_match(tmp_path):
    ledger, task, registry = setup(tmp_path / "tasks.json", AutonomyLevel.OBSERVE)
    executor = AgentExecutor(ledger, registry, AutonomyLevel.SUPERVISED)
    with pytest.raises(ValueError, match="exactly match"):
        executor.execute(task.task_id, [PlannedToolCall("other", "news.search", {})])
    result = executor.execute(task.task_id)
    assert result["status"] == "approval_required"
    assert ledger.get_task(task.task_id).status is TaskStatus.APPROVAL_REQUIRED


def test_tool_failure_never_marks_task_complete(tmp_path):
    ledger, task, registry = setup(tmp_path / "tasks.json", AutonomyLevel.ROUTINE)
    registry._tools["news.search"] = ToolDefinition("news.search", "fails", {"type": "object"},
        ToolPermission.READ_ONLY, lambda _args: None, 1, {"type": "object"})
    executor = AgentExecutor(ledger, registry, AutonomyLevel.SUPERVISED)
    with pytest.raises(Exception):
        executor.execute(task.task_id)
    assert ledger.get_task(task.task_id).status is TaskStatus.FAILED


def test_cancellation_during_tool_call_never_reports_completion(tmp_path):
    ledger, task, registry = setup(tmp_path / "tasks.json", AutonomyLevel.ROUTINE)
    executor = AgentExecutor(ledger, registry, AutonomyLevel.SUPERVISED)
    registry._tools["news.search"] = ToolDefinition("news.search", "cancel", {"type": "object"},
        ToolPermission.READ_ONLY,
        lambda _args: (executor.cancel(task.task_id) or {"headline": "returned after cancel"}),
        1, {"type": "object", "required": ["headline"]})
    result = executor.execute(task.task_id)
    assert result["status"] == "cancelled"
    assert ledger.get_task(task.task_id).status is TaskStatus.CANCELLED
