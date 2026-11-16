import asyncio
import time
from threading import Event

import pytest

from brain.agent_controller import AgentController
from brain.caretaker import AutonomyLevel, CaretakerLedger, Task, TaskStatus


class Planner:
    def plan(self, objective, scope, max_steps, parent_task_id):
        return ({"step_id": "s1", "tool_name": "test.read", "arguments": {},
                 "consequential": False, "parent_task_id": parent_task_id},)


class Executor:
    def __init__(self, ledger):
        self.ledger = ledger

    async def execute(self, task_id, owner_id="admin", cancellation=None):
        self.ledger.transition(task_id, TaskStatus.EXECUTING)
        await cancellation.wait()
        self.ledger.transition(task_id, TaskStatus.CANCELLED)
        return {"status": "cancelled", "results": []}


def test_controller_plans_off_loop_and_persists_auditable_plan(tmp_path):
    async def scenario():
        ledger = CaretakerLedger(tmp_path / "tasks.json")
        controller = AgentController(ledger, Planner(), Executor(ledger), AutonomyLevel.ROUTINE)
        task = await controller.plan("read news", "search read only")
        assert task.status is TaskStatus.PENDING
        assert task.execution_plan[0]["parent_task_id"] == task.task_id
        assert [event.event for event in ledger.events] == [
            "task_created", "plan_generation_started", "request_understood", "plan_persisted",
            "plan_generated", "status:pending"]

    asyncio.run(scenario())


def test_controller_rejects_duplicate_active_runs_and_cancels(tmp_path):
    async def scenario():
        ledger = CaretakerLedger(tmp_path / "tasks.json")
        task = ledger.create_task(Task(
            "read", "read only", ("s1",), AutonomyLevel.ROUTINE,
            execution_plan=({"step_id": "s1", "tool_name": "test.read",
                             "arguments": {}, "consequential": False},)))
        controller = AgentController(ledger, Planner(), Executor(ledger), AutonomyLevel.ROUTINE)
        run = asyncio.create_task(controller.execute(task.task_id))
        await asyncio.sleep(0.03)
        with pytest.raises(RuntimeError, match="already executing"):
            await controller.execute(task.task_id)
        cancelled = await controller.cancel(task.task_id)
        assert cancelled.status is TaskStatus.CANCELLED
        assert (await run)["status"] == "cancelled"

    asyncio.run(scenario())


def test_controller_planning_timeout_marks_task_failed(tmp_path):
    class SlowPlanner(Planner):
        def plan(self, *args):
            time.sleep(0.05)
            return super().plan(*args)

    async def scenario():
        ledger = CaretakerLedger(tmp_path / "tasks.json")
        controller = AgentController(ledger, SlowPlanner(), Executor(ledger),
            AutonomyLevel.ROUTINE, planning_timeout=0.001)
        with pytest.raises(asyncio.TimeoutError):
            await controller.plan("read", "scope")
        assert ledger.list_tasks()[0].status is TaskStatus.FAILED

    asyncio.run(scenario())
