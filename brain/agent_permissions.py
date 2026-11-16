"""Backend permission decisions and task/action-bound approval receipts."""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass

from brain.caretaker import AutonomyLevel, CaretakerLedger, Task, TaskStatus
from brain.tool_registry import ToolPermission, ToolRegistry


@dataclass(frozen=True)
class PermissionDecision:
    decision: str  # allowed, approval_required, denied
    reason: str
    approval_digest: str | None = None


class PermissionManager:
    """Fail-closed autonomy policy; only configured level-3 tools run unattended."""

    def __init__(self, registry: ToolRegistry, policy_level: AutonomyLevel,
                 low_risk_tools: set[str] | frozenset[str] = frozenset()):
        self.registry = registry
        self.policy_level = AutonomyLevel(policy_level)
        self.low_risk_tools = frozenset(low_risk_tools)

    def approval_digest(self, task: Task, step: dict, owner_id: str | None = None) -> str:
        payload = {
            "task_id": task.task_id,
            "owner_id": owner_id or task.owner_id,
            "objective": task.objective,
            "scope": task.scope,
            "step_id": step["step_id"],
            "tool_name": step["tool_name"],
            "arguments": step.get("arguments", {}),
            "dependencies": list(step.get("dependencies", ())),
            "description": step.get("description", ""),
            "expected_output": step.get("expected_output", ""),
            "verification_criteria": list(step.get("verification_criteria", ())),
            "permission": step.get("permission_requirement", "read_only"),
        }
        serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def approve(self, ledger: CaretakerLedger, task_id: str, step_id: str,
                approval_digest: str, owner_id: str) -> dict:
        task = ledger.get_task(task_id)
        if owner_id != task.owner_id:
            raise PermissionError("task belongs to a different owner")
        if task.status not in {TaskStatus.PENDING, TaskStatus.WAITING_FOR_APPROVAL,
                               TaskStatus.PARTIALLY_COMPLETED, TaskStatus.FAILED}:
            raise ValueError("approval is only accepted before an action starts")
        step = next((item for item in task.execution_plan if item.get("step_id") == step_id), None)
        if step is None:
            raise ValueError("approval step is not part of this task")
        expected = self.approval_digest(task, step, owner_id)
        if not hmac.compare_digest(expected, approval_digest):
            raise PermissionError("approval does not match this task action and arguments")
        if task.approved_actions.get(step_id) == expected:
            return {"approved": True, "step_id": step_id, "approval_digest": expected}
        decision = self.authorize(task, step, owner_id)
        if decision.decision != "approval_required":
            raise ValueError("this action does not require an explicit approval")
        ledger.approve_action(task_id, step_id, expected, owner_id)
        return {"approved": True, "step_id": step_id, "approval_digest": expected}

    def authorize(self, task: Task, step: dict, owner_id: str) -> PermissionDecision:
        if owner_id != task.owner_id:
            return PermissionDecision("denied", "task owner mismatch")
        try:
            tool = self.registry.get(step["tool_name"])
        except Exception as exc:
            return PermissionDecision("denied", f"unregistered tool: {exc}")
        level = min(task.autonomy, self.policy_level)
        if level <= AutonomyLevel.RECOMMEND:
            return PermissionDecision("denied", "autonomy level permits suggestions only")
        digest = self.approval_digest(task, step, owner_id)
        if task.approved_actions.get(step["step_id"]) == digest:
            return PermissionDecision("allowed", "action-specific approval is valid", digest)
        if (level == AutonomyLevel.SUPERVISED
                and tool.permission is ToolPermission.READ_ONLY
                and tool.name in self.low_risk_tools):
            return PermissionDecision("allowed", "preconfigured low-risk operation", digest)
        return PermissionDecision(
            "approval_required",
            "this autonomy level or action requires explicit approval",
            digest,
        )

    def approval_requests(self, task: Task, owner_id: str) -> list[dict]:
        if owner_id != task.owner_id:
            raise PermissionError("task belongs to a different owner")
        result = []
        for step in task.execution_plan:
            decision = self.authorize(task, step, owner_id)
            if decision.decision == "approval_required":
                tool = self.registry.get(step["tool_name"])
                result.append({
                    "step_id": step["step_id"],
                    "description": step["description"],
                    "tool_name": tool.name,
                    "arguments": step.get("arguments", {}),
                    "permission": tool.permission.name.lower(),
                    "expected_output": step.get("expected_output", ""),
                    "reason": decision.reason,
                    "approval_digest": decision.approval_digest,
                })
        return result
