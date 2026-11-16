import asyncio
import time
from threading import Barrier, Event as ThreadEvent

import pytest

from brain.agent_execution import AgentExecutionEngine
from brain.agent_controller import AgentController
from brain.agent_permissions import PermissionManager
from brain.caretaker import AutonomyLevel, CaretakerLedger, Task, TaskStatus
from brain.result_verification import ResultVerifier
from brain.tool_registry import ToolDefinition, ToolError, ToolPermission, ToolRegistry


def _tool_registry(handler=None, *, retry_attempts=0):
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        "test.read", "Deterministic test read", {"type": "object", "properties": {},
        "additionalProperties": False}, ToolPermission.READ_ONLY,
        handler or (lambda _args: {"value": "observed"}), 2,
        {"type": "object", "required": ["value"]}, retry_attempts=retry_attempts))
    return registry


def _query_registry():
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        "test.read", "Read query", {"type": "object", "properties": {"query": {"type": "string"}},
        "required": ["query"], "additionalProperties": False}, ToolPermission.READ_ONLY,
        lambda args: {"value": args["query"]}, 2,
        {"type": "object", "required": ["value"]}))
    return registry


def _task(autonomy=AutonomyLevel.SUPERVISED, *, owner="owner", parallel=False):
    step = {"step_id": "s1", "description": "Read a value", "dependencies": [],
        "tool_name": "test.read", "arguments": {}, "permission_requirement": "read_only",
        "expected_output": "A value", "verification_criteria": ["schema_valid", "non_empty", "expected_output_match"],
        "parallel_safe": parallel, "idempotent": True, "status": "pending"}
    return Task("Read a value", "Read-only", ("s1",), autonomy, owner_id=owner,
                execution_plan=(step,))


def test_verifier_rejects_schema_only_and_negative_sentinel_outputs():
    registry = _tool_registry(lambda _args: {"value": "no result"})
    verifier = ResultVerifier(registry)
    assert verifier.verify("test.read", {"value": "ok"}, ("schema_valid",)).state.value == "partially_verified"
    assert verifier.verify("test.read", {"value": "no result"},
                           ("schema_valid", "non_empty", "expected_output_match"),
                           expected_output="A useful value").state.value == "partially_verified"
    matched = verifier.verify("test.read", {"value": "A useful value"},
        ("schema_valid", "non_empty", "expected_output_match"), expected_output="A useful value")
    assert matched.state.value == "verified"


@pytest.mark.asyncio
async def test_engine_verifies_output_before_completed(tmp_path):
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(_task())
    registry = _tool_registry()
    permissions = PermissionManager(registry, AutonomyLevel.SUPERVISED, {"test.read"})
    engine = AgentExecutionEngine(ledger, registry, permissions, ResultVerifier(registry))
    result = await engine.execute(task.task_id, "owner")
    stored = ledger.get_task(task.task_id)
    assert result["status"] == "completed"
    assert stored.status is TaskStatus.COMPLETED
    assert stored.step_verification["s1"]["output_sha256"]


@pytest.mark.asyncio
async def test_engine_runs_dependency_graph_in_waves(tmp_path):
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    steps = []
    for step_id, dependencies in (("a", []), ("b", []), ("c", ["a", "b"])):
        steps.append({"step_id": step_id, "description": step_id, "dependencies": dependencies,
            "tool_name": "test.read", "arguments": {}, "permission_requirement": "read_only",
            "expected_output": "A value", "verification_criteria": ["schema_valid", "non_empty", "expected_output_match"],
            "parallel_safe": True, "idempotent": True, "status": "pending"})
    task = ledger.create_task(Task("graph", "read-only", tuple(s["step_id"] for s in steps),
        AutonomyLevel.SUPERVISED, owner_id="owner", execution_plan=tuple(steps)))
    registry = _tool_registry()
    manager = PermissionManager(registry, AutonomyLevel.SUPERVISED, {"test.read"})
    result = await AgentExecutionEngine(ledger, registry, manager).execute(task.task_id, "owner")
    assert result["status"] == "completed"
    assert set(ledger.get_task(task.task_id).completed_steps) == {"a", "b", "c"}


@pytest.mark.asyncio
async def test_independent_safe_steps_run_in_parallel(tmp_path):
    barrier = Barrier(2)
    registry = _tool_registry(lambda _args: (barrier.wait(timeout=1), {"value": "observed"})[1])
    steps = tuple({"step_id": sid, "description": sid, "dependencies": [],
        "tool_name": "test.read", "arguments": {}, "permission_requirement": "read_only",
        "expected_output": "A value", "verification_criteria": [
            "schema_valid", "non_empty", "expected_output_match"],
        "parallel_safe": True, "idempotent": True} for sid in ("a", "b"))
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(Task("read together", "read-only", ("a", "b"),
        AutonomyLevel.SUPERVISED, owner_id="owner", execution_plan=steps))
    manager = PermissionManager(registry, AutonomyLevel.SUPERVISED, {"test.read"})
    result = await AgentExecutionEngine(ledger, registry, manager).execute(task.task_id, "owner")
    assert result["status"] == "completed"


@pytest.mark.asyncio
async def test_level_zero_denies_execution_without_calling_tool(tmp_path):
    calls = []
    registry = _tool_registry(lambda _args: calls.append(True) or {"value": "observed"})
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(_task(AutonomyLevel.OBSERVE))
    engine = AgentExecutionEngine(ledger, registry, PermissionManager(registry, AutonomyLevel.OBSERVE))
    result = await engine.execute(task.task_id, "owner")
    assert result["status"] == "failed"
    assert calls == []


@pytest.mark.asyncio
async def test_invalid_tool_output_fails_instead_of_completing(tmp_path):
    registry = _tool_registry(lambda _args: {"unexpected": "value"})
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(_task())
    manager = PermissionManager(registry, AutonomyLevel.SUPERVISED, {"test.read"})
    result = await AgentExecutionEngine(ledger, registry, manager).execute(task.task_id, "owner")
    assert result["status"] == "failed"
    assert ledger.get_task(task.task_id).status is TaskStatus.FAILED


@pytest.mark.asyncio
async def test_tool_timeout_is_persisted_as_failure(tmp_path):
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        "test.read", "Slow read", {"type": "object", "properties": {}, "additionalProperties": False},
        ToolPermission.READ_ONLY, lambda _args: (time.sleep(.05), {"value": "ok"})[1], .005,
        {"type": "object", "required": ["value"]}, retry_attempts=0))
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(_task())
    manager = PermissionManager(registry, AutonomyLevel.SUPERVISED, {"test.read"})
    result = await AgentExecutionEngine(ledger, registry, manager).execute(task.task_id, "owner")
    assert result["status"] == "failed"
    assert ledger.get_task(task.task_id).execution_log[-1]["error_type"] == "ToolError"


@pytest.mark.asyncio
async def test_level_two_requires_action_bound_owner_approval(tmp_path):
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(_task(AutonomyLevel.ROUTINE))
    registry = _tool_registry()
    manager = PermissionManager(registry, AutonomyLevel.ROUTINE)
    engine = AgentExecutionEngine(ledger, registry, manager)
    pending = await engine.execute(task.task_id, "owner")
    assert pending["status"] == "waiting_for_approval"
    assert any(event.event == "approval_requested" for event in ledger.events)
    request = manager.approval_requests(ledger.get_task(task.task_id), "owner")[0]
    with pytest.raises(PermissionError):
        manager.approve(ledger, task.task_id, "s1", request["approval_digest"], "other")
    with pytest.raises(PermissionError):
        manager.approve(ledger, task.task_id, "s1", "0" * 64, "owner")
    manager.approve(ledger, task.task_id, "s1", request["approval_digest"], "owner")
    assert any(event.event == "approval_granted" for event in ledger.events)
    result = await engine.execute(task.task_id, "owner")
    assert result["status"] == "completed"


@pytest.mark.asyncio
async def test_idempotent_read_retries_only_retryable_transient_errors(tmp_path):
    calls = 0

    def handler(_args):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ToolError("temporary", retryable=True)
        return {"value": "observed"}

    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(_task())
    registry = _tool_registry(handler, retry_attempts=1)
    manager = PermissionManager(registry, AutonomyLevel.SUPERVISED, {"test.read"})
    result = await AgentExecutionEngine(ledger, registry, manager).execute(task.task_id, "owner")
    assert result["status"] == "completed"
    assert calls == 2
    assert ledger.get_task(task.task_id).execution_log[-1]["attempts"] == 2


@pytest.mark.asyncio
async def test_cancelled_task_never_reports_completed(tmp_path):
    started = ThreadEvent()

    def handler(_args):
        started.set()
        import time
        time.sleep(.1)
        return {"value": "observed"}

    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(_task())
    registry = _tool_registry(handler)
    manager = PermissionManager(registry, AutonomyLevel.SUPERVISED, {"test.read"})
    cancel = asyncio.Event()
    engine = AgentExecutionEngine(ledger, registry, manager)
    work = asyncio.create_task(engine.execute(task.task_id, "owner", cancel))
    await asyncio.to_thread(started.wait)
    cancel.set()
    await work
    assert ledger.get_task(task.task_id).status is TaskStatus.CANCELLED


@pytest.mark.asyncio
async def test_replan_preserves_task_and_avoids_repeating_verified_call(tmp_path):
    registry = _query_registry()
    old_steps = tuple({"step_id": sid, "description": sid, "dependencies": [],
        "tool_name": "test.read", "arguments": {"query": query},
        "permission_requirement": "read_only", "expected_output": query,
        "verification_criteria": ["schema_valid", "non_empty", "expected_output_match"],
        "parallel_safe": True, "idempotent": True}
        for sid, query in (("done", "alpha"), ("broken", "broken")))
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(Task("Collect facts", "Read only", ("done", "broken"),
        AutonomyLevel.SUPERVISED, owner_id="owner", execution_plan=old_steps))
    ledger.transition(task.task_id, TaskStatus.EXECUTING)
    ledger.record_step_status(task.task_id, "done", "verified",
        verification={"output_sha256": "a" * 64, "evidence": ["schema_valid"]})
    ledger.record_step_status(task.task_id, "broken", "failed", attempts=1,
        error_type="TimeoutError")
    ledger.transition(task.task_id, TaskStatus.PARTIALLY_COMPLETED)

    class Planner:
        def plan(self, *_args):
            return ({"step_id": "next", "description": "Continue collection", "dependencies": [],
                "tool_name": "test.read", "arguments": {"query": "beta"},
                "permission_requirement": "read_only", "expected_output": "beta",
                "verification_criteria": ["schema_valid", "non_empty", "expected_output_match"],
                "parallel_safe": True, "idempotent": True},)

    manager = PermissionManager(registry, AutonomyLevel.SUPERVISED, {"test.read"})
    engine = AgentExecutionEngine(ledger, registry, manager)
    controller = AgentController(ledger, Planner(), engine, AutonomyLevel.SUPERVISED)
    replanned = await controller.replan(task.task_id, "owner")
    assert replanned.task_id == task.task_id
    assert replanned.status is TaskStatus.PENDING
    assert replanned.planned_steps == ("next",)
    assert replanned.step_statuses == {}
    assert "do not repeat" in replanned.scope.casefold()
