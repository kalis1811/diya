"""Async coordinator for planning, policy-gated execution, cancellation, and status."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, Callable

from brain.agent_execution import AgentExecutionEngine
from brain.agent_planner import AgentPlanner
from brain.caretaker import AutonomyLevel, CaretakerLedger, Task, TaskStatus
from brain.reasoning import ReasoningPipeline

logger = logging.getLogger(__name__)


@dataclass
class AgentRunContext:
    task_id: str
    started_at: float = field(default_factory=time.monotonic)
    current_step: str | None = None
    cancellation: asyncio.Event = field(default_factory=asyncio.Event)
    execution: asyncio.Task | None = None
    retries: int = 0


class AgentController:
    """One owner for task lifecycle; long model/tool calls never block the ASGI loop."""

    def __init__(self, ledger: CaretakerLedger, planner: AgentPlanner,
                 executor: AgentExecutionEngine, policy_level: AutonomyLevel,
                 *, planning_timeout: float = 120.0, execution_timeout: float = 300.0,
                 reasoning: ReasoningPipeline | Callable[[], ReasoningPipeline | None] | None = None):
        self.ledger, self.planner, self.executor = ledger, planner, executor
        self.policy_level = AutonomyLevel(policy_level)
        self.reasoning = reasoning or ReasoningPipeline()
        self.planning_timeout, self.execution_timeout = planning_timeout, execution_timeout
        self._contexts: dict[str, AgentRunContext] = {}
        self._active: set[str] = set()
        self._guard = Lock()

    async def plan(self, objective: str, scope: str, max_steps: int = 10,
                   owner_id: str = "admin") -> Task:
        task = self.ledger.create_task(Task(
            objective=objective, scope=scope, planned_steps=(),
            execution_plan=(), max_steps=max_steps,
            autonomy=self.policy_level, owner_id=owner_id,
            status=TaskStatus.PLANNING,
        ))
        context = AgentRunContext(task.task_id)
        with self._guard:
            self._active.add(task.task_id)
            self._contexts[task.task_id] = context
        self.ledger.record_event(task.task_id, "plan_generation_started")
        started = time.perf_counter()
        try:
            reasoning = self.reasoning() if callable(self.reasoning) else self.reasoning
            reasoning = reasoning or ReasoningPipeline()
            understood = await asyncio.to_thread(reasoning.understand, objective)
            self.ledger.record_event(task.task_id, "request_understood", detail={
                "intent": understood.intent[:80],
                "needs_memory": understood.needs_memory,
                "needs_rag": understood.needs_rag,
                "needs_tools": understood.needs_tools,
                "confidence": round(understood.confidence, 2),
            })
            if context.cancellation.is_set():
                self.ledger.transition(task.task_id, TaskStatus.CANCELLED)
                self.ledger.record_event(task.task_id, "planning_cancelled")
                return self.ledger.get_task(task.task_id)
            context.execution = asyncio.create_task(asyncio.to_thread(
                self.planner.plan, objective, scope, max_steps, task.task_id))
            proposal = await asyncio.wait_for(
                asyncio.shield(context.execution), timeout=self.planning_timeout)
            if context.cancellation.is_set():
                self.ledger.transition(task.task_id, TaskStatus.CANCELLED)
                self.ledger.record_event(task.task_id, "planning_cancelled")
                return self.ledger.get_task(task.task_id)
            plan = tuple(getattr(proposal, "steps", proposal))
            self.ledger.set_execution_plan(
                task.task_id, plan,
                complexity=getattr(proposal, "complexity", 1),
                risk=getattr(proposal, "risk", "low"),
                missing_information=getattr(proposal, "missing_information", ()),
            )
            self.ledger.record_event(
                task.task_id, "plan_generated",
                detail={"step_count": len(plan),
                        "planning_ms": round((time.perf_counter() - started) * 1000)})
            self.ledger.transition(task.task_id, TaskStatus.PENDING)
            return self.ledger.get_task(task.task_id)
        except Exception as exc:
            current = self.ledger.get_task(task.task_id)
            if current.status == TaskStatus.PLANNING:
                self.ledger.transition(task.task_id, TaskStatus.CANCELLED if context.cancellation.is_set()
                                       else TaskStatus.FAILED)
            self.ledger.record_event(task.task_id, "plan_generation_failed",
                                     detail={"error_type": type(exc).__name__})
            logger.warning("Agent planning failed task_id=%s error_type=%s",
                           task.task_id, type(exc).__name__)
            raise
        finally:
            if context.execution is not None and not context.execution.done():
                context.execution.add_done_callback(lambda _done: self._finish_run(task.task_id))
            else:
                self._finish_run(task.task_id)

    async def replan(self, task_id: str, owner_id: str = "admin") -> Task:
        task = self.ledger.get_task(task_id)
        if task.owner_id != owner_id:
            raise PermissionError("task belongs to a different owner")
        if task.status not in {TaskStatus.FAILED, TaskStatus.PARTIALLY_COMPLETED}:
            raise ValueError("only failed or partial tasks can be replanned")
        old_plan = tuple(task.execution_plan)
        for step in old_plan:
            tool = self.executor.registry.get(step["tool_name"])
            if tool.permission.value != 0 or not tool.idempotent:
                raise PermissionError("replanning is disabled after non-read-only or non-idempotent work")
        completed_signatures = {
            (step["tool_name"], json.dumps(step.get("arguments", {}), sort_keys=True))
            for step in old_plan if task.step_statuses.get(step["step_id"]) == "verified"
        }
        completed_names = [step["step_id"] for step in old_plan
                           if task.step_statuses.get(step["step_id"]) == "verified"]
        failed_names = [step_id for step_id, state in task.step_statuses.items()
                        if state in {"failed", "unverified", "partially_verified"}]
        recovery_note = ("Recover from failed steps " + ", ".join(failed_names[:10])
                         + ". Previously verified steps " + ", ".join(completed_names[:10])
                         + " are complete; do not repeat their same tool and arguments.")
        scope = f"{task.scope[:650]}\nRecovery instructions: {recovery_note}"[:1000]
        with self._guard:
            if task_id in self._active:
                raise RuntimeError("task is already executing")
            self._active.add(task_id)
            context = AgentRunContext(task_id)
            self._contexts[task_id] = context
        try:
            self.ledger.begin_replan(task_id, scope)
            self.ledger.record_event(task_id, "replan_generation_started", detail={
                "completed_count": len(completed_names), "failed_count": len(failed_names)})
            if context.cancellation.is_set():
                self.ledger.transition(task_id, TaskStatus.CANCELLED)
                self.ledger.record_event(task_id, "replanning_cancelled")
                return self.ledger.get_task(task_id)
            started = time.perf_counter()
            context.execution = asyncio.create_task(asyncio.to_thread(
                self.planner.plan, task.objective, scope, min(task.max_steps, 20), task_id))
            proposal = await asyncio.wait_for(asyncio.shield(context.execution),
                                              timeout=self.planning_timeout)
            if context.cancellation.is_set():
                self.ledger.transition(task_id, TaskStatus.CANCELLED)
                self.ledger.record_event(task_id, "replanning_cancelled")
                return self.ledger.get_task(task_id)
            steps = tuple(getattr(proposal, "steps", proposal))
            for step in steps:
                signature = (step["tool_name"],
                             json.dumps(step.get("arguments", {}), sort_keys=True))
                if signature in completed_signatures:
                    raise ValueError("replan repeated an already verified tool operation")
            self.ledger.set_execution_plan(
                task_id, steps,
                complexity=getattr(proposal, "complexity", 1),
                risk=getattr(proposal, "risk", "low"),
                missing_information=getattr(proposal, "missing_information", ()),
            )
            self.ledger.record_event(task_id, "replan_generated", detail={
                "step_count": len(steps),
                "planning_ms": round((time.perf_counter() - started) * 1000)})
            self.ledger.transition(task_id, TaskStatus.PENDING)
            return self.ledger.get_task(task_id)
        except Exception as exc:
            fresh = self.ledger.get_task(task_id)
            if fresh.status == TaskStatus.PLANNING:
                self.ledger.transition(task_id, TaskStatus.CANCELLED if context.cancellation.is_set()
                                       else TaskStatus.FAILED)
            self.ledger.record_event(task_id, "replan_generation_failed",
                                     detail={"error_type": type(exc).__name__})
            raise
        finally:
            if context.execution is not None and not context.execution.done():
                context.execution.add_done_callback(lambda _done: self._finish_run(task_id))
            else:
                self._finish_run(task_id)

    async def execute(self, task_id: str, owner_id: str = "admin") -> dict[str, Any]:
        with self._guard:
            if task_id in self._active:
                raise RuntimeError("task is already executing")
            self._active.add(task_id)
            context = AgentRunContext(task_id)
            self._contexts[task_id] = context
        try:
            self.ledger.record_event(task_id, "controller_execution_started")
            work = asyncio.create_task(self.executor.execute(
                task_id, owner_id=owner_id, cancellation=context.cancellation))
            context.execution = work
            try:
                result = await asyncio.wait_for(asyncio.shield(work), timeout=self.execution_timeout)
            except asyncio.TimeoutError:
                context.cancellation.set()
                self.ledger.record_event(task_id, "controller_execution_timeout")
                try:
                    result = await asyncio.wait_for(asyncio.shield(work), timeout=5)
                except asyncio.TimeoutError:
                    self.ledger.record_event(task_id, "controller_cancellation_pending")
                    return {"status": "cancellation_requested", "reason": "execution_timeout",
                            "results": []}
            self.ledger.record_event(task_id, "controller_execution_finished",
                                     detail={"duration_ms": round((time.monotonic() - context.started_at) * 1000),
                                             "result_status": result.get("status", "unknown")})
            return result
        finally:
            if context.execution is not None and not context.execution.done():
                context.execution.add_done_callback(lambda _done: self._finish_run(task_id))
            else:
                self._finish_run(task_id)

    def _finish_run(self, task_id: str) -> None:
        with self._guard:
            self._active.discard(task_id)
            self._contexts.pop(task_id, None)

    async def cancel(self, task_id: str) -> Task:
        task = self.ledger.get_task(task_id)
        if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
            raise ValueError(f"task cannot be cancelled from status {task.status.value}")
        with self._guard:
            context = self._contexts.get(task_id)
            if context is not None:
                context.cancellation.set()
                work = context.execution
            else:
                work = None
        if work is not None:
            try:
                await asyncio.wait_for(asyncio.shield(work), timeout=5)
            except (asyncio.TimeoutError, Exception):
                pass
        if context is None:
            if task.status in {TaskStatus.PENDING, TaskStatus.WAITING_FOR_APPROVAL,
                               TaskStatus.PARTIALLY_COMPLETED}:
                self.ledger.transition(task_id, TaskStatus.CANCELLED)
        self.ledger.record_event(task_id, "controller_cancellation_requested")
        return self.ledger.get_task(task_id)

    def status(self, task_id: str) -> dict[str, Any]:
        task = self.ledger.get_task(task_id)
        with self._guard:
            context = self._contexts.get(task_id)
            active = context is not None
            current_step = (context.current_step if context and context.current_step else next(
                (step_id for step_id, state in task.step_statuses.items() if state == "executing"), None))
        return {"task": task, "active": active, "current_step": current_step}
