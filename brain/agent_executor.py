"""Bounded task execution over registered tools only; never executes shell text."""
from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass
from threading import Event, RLock
from typing import Any

from brain.caretaker import (AutonomyLevel, CaretakerLedger, TaskStatus)
from brain.result_verification import ResultVerifier, VerificationState
from brain.tool_registry import ToolPermission, ToolRegistry


@dataclass(frozen=True)
class PlannedToolCall:
    step_id: str
    tool_name: str
    arguments: dict[str, Any]
    consequential: bool = False


class AgentExecutor:
    def __init__(self, ledger: CaretakerLedger, registry: ToolRegistry,
                 policy_level: AutonomyLevel):
        self.ledger, self.registry = ledger, registry
        self.verifier = ResultVerifier(registry)
        self.policy_level = AutonomyLevel(policy_level)
        self._cancelled: set[str] = set()
        self._lock = RLock()

    def cancel(self, task_id: str) -> None:
        with self._lock:
            self._cancelled.add(task_id)
        task = self.ledger.get_task(task_id)
        if task.status in {TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.APPROVAL_REQUIRED}:
            self.ledger.transition(task_id, TaskStatus.CANCELLED)

    def execute(self, task_id: str, calls: list[PlannedToolCall] | None = None, *,
                user_approved: bool = False, cancellation: Event | None = None) -> dict:
        task = self.ledger.get_task(task_id)
        if not task.execution_plan:
            raise ValueError("a typed tool plan must be saved before execution")
        persisted_calls = [PlannedToolCall(
            step["step_id"], step["tool_name"], step.get("arguments", {}),
            step.get("consequential", False)) for step in task.execution_plan]
        calls = persisted_calls if calls is None else calls
        if tuple(call.step_id for call in calls) != task.planned_steps:
            raise ValueError("execution calls must exactly match the approved task plan")
        if calls != persisted_calls:
            raise ValueError("execution details must match the persisted approved tool plan")
        if task.status not in {TaskStatus.PENDING, TaskStatus.APPROVAL_REQUIRED}:
            raise ValueError(f"task cannot execute from status {task.status.value}")
        if task.status == TaskStatus.APPROVAL_REQUIRED:
            self.ledger.transition(task_id, TaskStatus.RUNNING, user_approved=user_approved)
        else:
            self.ledger.transition(task_id, TaskStatus.RUNNING)
        evidence = []
        results = []
        try:
            for call in calls:
                with self._lock:
                    if task_id in self._cancelled or (cancellation and cancellation.is_set()):
                        raise _Cancelled()
                tool = self.registry.get(call.tool_name)
                level = min(task.autonomy, self.policy_level)
                required = tool.permission
                if call.consequential:
                    permitted = self.ledger.authorize_action(
                        task_id, consequential=True, user_approved=user_approved,
                        policy_level=self.policy_level)
                else:
                    permitted = level >= AutonomyLevel.ROUTINE and required <= ToolPermission.READ_ONLY
                    self.ledger.authorize_action(task_id, policy_level=self.policy_level)
                if not permitted:
                    self.ledger.transition(task_id, TaskStatus.APPROVAL_REQUIRED)
                    return {"status": "approval_required", "results": results}
                result = self.registry.execute(call.tool_name, call.arguments,
                    max_permission=ToolPermission.EXTERNAL_WRITE if call.consequential else ToolPermission.READ_ONLY)
                if result is None or result == "":
                    raise RuntimeError(f"tool {call.tool_name} returned no verifiable result")
                with self._lock:
                    if task_id in self._cancelled:
                        raise _Cancelled()
                proof = json.dumps(result, ensure_ascii=False, sort_keys=True, default=str)
                verification = self.verifier.verify(
                    call.tool_name, result,
                    tuple(next(step.get("verification_criteria", ()) for step in task.execution_plan
                               if step.get("step_id") == call.step_id)
                          or ("schema_valid", "non_empty", "expected_output_match")),
                    expected_output=next(step.get("expected_output", "result")
                                         for step in task.execution_plan
                                         if step.get("step_id") == call.step_id))
                if verification.state is not VerificationState.VERIFIED:
                    raise RuntimeError("tool result did not pass expected-output verification")
                self.ledger.record_step_status(task_id, call.step_id, "verified",
                    verification={"evidence": list(verification.evidence),
                                  "output_sha256": hashlib.sha256(proof.encode("utf-8")).hexdigest()})
                evidence.append(f"{call.step_id}: {proof[:500]}")
                results.append({"step_id": call.step_id, "tool": call.tool_name, "result": result})
            self.ledger.transition(task_id, TaskStatus.COMPLETED,
                                   verification_evidence=tuple(evidence))
            return {"status": "completed", "results": results,
                    "verification_evidence": evidence}
        except _Cancelled:
            return {"status": "cancelled", "results": results}
        except Exception:
            fresh = self.ledger.get_task(task_id)
            if fresh.status is TaskStatus.CANCELLED:
                return {"status": "cancelled", "results": results}
            if fresh.status == TaskStatus.RUNNING:
                self.ledger.transition(task_id, TaskStatus.FAILED)
            raise


class _Cancelled(Exception):
    pass
