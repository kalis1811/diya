"""Bounded DAG execution over approved, registered application tools."""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import Any

from brain.agent_permissions import PermissionManager
from brain.caretaker import CaretakerLedger, TaskStatus
from brain.result_verification import ResultVerifier, VerificationState
from brain.tool_registry import ToolError, ToolPermission, ToolRegistry


class AgentExecutionEngine:
    def __init__(self, ledger: CaretakerLedger, registry: ToolRegistry,
                 permissions: PermissionManager, verifier: ResultVerifier | None = None,
                 max_concurrency: int = 3):
        self.ledger, self.registry, self.permissions = ledger, registry, permissions
        self.verifier = verifier or ResultVerifier(registry)
        self.max_concurrency = max(1, min(max_concurrency, 8))

    async def execute(self, task_id: str, owner_id: str,
                      cancellation: asyncio.Event | None = None) -> dict[str, Any]:
        cancellation = cancellation or asyncio.Event()
        task = self.ledger.get_task(task_id)
        if task.owner_id != owner_id:
            raise PermissionError("task belongs to a different owner")
        if not task.execution_plan:
            raise ValueError("a validated execution plan is required")
        if task.status not in {TaskStatus.PENDING, TaskStatus.WAITING_FOR_APPROVAL,
                               TaskStatus.PARTIALLY_COMPLETED, TaskStatus.FAILED}:
            raise ValueError(f"task cannot execute from status {task.status.value}")
        if task.status != TaskStatus.EXECUTING:
            self.ledger.transition(task_id, TaskStatus.EXECUTING)
        by_id = {step["step_id"]: step for step in task.execution_plan}
        semaphore = asyncio.Semaphore(self.max_concurrency)
        pending = {step_id for step_id in by_id
                   if task.step_statuses.get(step_id) != "verified"}
        for step_id in tuple(pending):
            if (task.step_statuses.get(step_id) in {"executing", "failed", "unverified", "partially_verified"}
                    and not by_id[step_id].get("idempotent", True)):
                if task.step_statuses.get(step_id) != "unverified":
                    self.ledger.record_step_status(task_id, step_id, "unverified",
                        verification={"evidence": ["non_idempotent_result_not_safely_repeatable"]}, attempts=0)
                pending.remove(step_id)

        results: list[dict[str, Any]] = []
        waiting: list[str] = []
        failed: list[str] = []
        while pending:
            if cancellation.is_set():
                self._cancel(task_id, pending)
                return {"status": "cancelled", "results": results}
            task = self.ledger.get_task(task_id)
            ready = [by_id[sid] for sid in pending
                     if all(task.step_statuses.get(dep) == "verified"
                            for dep in by_id[sid].get("dependencies", ()))]
            blocked = [sid for sid in pending if any(
                task.step_statuses.get(dep) in {"failed", "unverified", "partially_verified", "cancelled"}
                for dep in by_id[sid].get("dependencies", ()))]
            for sid in blocked:
                self.ledger.record_step_status(task_id, sid, "unverified",
                    verification={"evidence": ["dependency_not_verified"]}, attempts=0)
                pending.remove(sid)
            if not ready:
                if pending:
                    for sid in pending:
                        self.ledger.record_step_status(task_id, sid, "unverified",
                            verification={"evidence": ["dependency_graph_incomplete"]}, attempts=0)
                    pending.clear()
                break
            # Authorize each ready step before starting the wave. A pending approval
            # leaves that operation untouched and visible to the owner.
            allowed = []
            for step in ready:
                decision = self.permissions.authorize(task, step, owner_id)
                if decision.decision == "denied":
                    self.ledger.record_step_status(task_id, step["step_id"], "failed",
                        verification={"evidence": [decision.reason]}, attempts=0,
                        error_type="PermissionDenied")
                    failed.append(step["step_id"])
                    pending.remove(step["step_id"])
                elif decision.decision == "approval_required":
                    waiting.append(step["step_id"])
                else:
                    allowed.append(step)
            if waiting:
                for step in allowed:
                    await self._run(step, task, task_id, owner_id, semaphore,
                                    cancellation, results, pending, failed)
                latest = self.ledger.get_task(task_id)
                if latest.status == TaskStatus.EXECUTING:
                    self.ledger.transition(task_id, TaskStatus.WAITING_FOR_APPROVAL)
                for step_id in waiting:
                    step = by_id[step_id]
                    self.ledger.record_event(task_id, "approval_requested", step_id=step_id,
                        detail={"tool_name": step["tool_name"],
                                "permission": step.get("permission_requirement", "unknown")})
                return {"status": "waiting_for_approval", "results": results,
                        "approval_step_ids": waiting}
            safe = [s for s in allowed if s.get("parallel_safe") and s.get("idempotent")
                    and self.registry.get(s["tool_name"]).permission == ToolPermission.READ_ONLY]
            serial = [s for s in allowed if s not in safe]
            await asyncio.gather(*(self._run(s, task, task_id, owner_id, semaphore,
                                              cancellation, results, pending, failed)
                                   for s in safe))
            for step in serial:
                await self._run(step, task, task_id, owner_id, semaphore,
                                cancellation, results, pending, failed)
            if cancellation.is_set():
                self._cancel(task_id, pending)
                return {"status": "cancelled", "results": results}

        latest = self.ledger.get_task(task_id)
        states = [latest.step_statuses.get(step_id, "unverified") for step_id in by_id]
        if all(state == "verified" for state in states):
            self.ledger.transition(task_id, TaskStatus.VERIFYING)
            proof = tuple(f"{sid}:{latest.step_verification[sid].get('output_sha256','')}"
                          for sid in by_id)
            self.ledger.transition(task_id, TaskStatus.COMPLETED,
                                   verification_evidence=proof)
            status = "completed"
        else:
            if latest.status == TaskStatus.EXECUTING:
                self.ledger.transition(task_id, TaskStatus.VERIFYING)
            if not any(state in {"verified", "partially_verified"} for state in states):
                self.ledger.transition(task_id, TaskStatus.FAILED)
                status = "failed"
            else:
                self.ledger.transition(task_id, TaskStatus.PARTIALLY_COMPLETED)
                status = "partially_completed"
        return {"status": status, "results": results,
                "verified_steps": [sid for sid in by_id if self.ledger.get_task(task_id).step_statuses.get(sid) == "verified"],
                "failed_steps": failed}

    async def _run(self, step, task, task_id, owner_id, semaphore, cancellation,
                   results, pending, failed):
        sid, name = step["step_id"], step["tool_name"]
        if cancellation.is_set():
            return
        tool = self.registry.get(name)
        self.ledger.record_step_status(task_id, sid, "executing", attempts=0)
        started = time.monotonic()
        attempts = 0
        try:
            limit = tool.retry_attempts if tool.idempotent and tool.permission == ToolPermission.READ_ONLY else 0
            while True:
                attempts += 1
                try:
                    async with semaphore:
                        if cancellation.is_set():
                            raise asyncio.CancelledError
                        result = await asyncio.wait_for(
                            asyncio.to_thread(self.registry.execute, name, step.get("arguments", {}),
                                max_permission=tool.permission), timeout=tool.timeout_seconds + 1)
                    break
                except ToolError as exc:
                    if not exc.retryable or attempts > limit:
                        raise
                    await asyncio.sleep(min(0.25 * (2 ** (attempts - 1)), 2.0))
            task = self.ledger.get_task(task_id)
            dependencies_verified = all(task.step_statuses.get(dep) == "verified"
                                        for dep in step.get("dependencies", ()))
            verified = self.verifier.verify(name, result,
                tuple(step.get("verification_criteria", ())), dependencies_verified,
                str(step.get("expected_output", "")))
            serialized = json.dumps(result, ensure_ascii=False, sort_keys=True, default=str)
            digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
            state = verified.state.value
            self.ledger.record_step_status(task_id, sid, state,
                verification={"evidence": list(verified.evidence), "output_sha256": digest},
                duration_ms=round((time.monotonic() - started) * 1000), attempts=attempts)
            results.append({"step_id": sid, "tool": name, "result": result,
                            "verification": state})
            if state != "verified":
                failed.append(sid)
        except asyncio.CancelledError:
            self.ledger.record_step_status(task_id, sid, "cancelled",
                verification={"evidence": ["cancellation_requested"]},
                duration_ms=round((time.monotonic() - started) * 1000), attempts=attempts)
        except Exception as exc:
            self.ledger.record_step_status(task_id, sid, "failed",
                verification={"evidence": ["tool_execution_failed"]},
                duration_ms=round((time.monotonic() - started) * 1000), attempts=attempts,
                error_type=type(exc).__name__)
            failed.append(sid)
        finally:
            pending.discard(sid)

    def _cancel(self, task_id: str, pending: set[str]) -> None:
        task = self.ledger.get_task(task_id)
        for sid in pending:
            if task.step_statuses.get(sid) not in {"verified", "failed", "cancelled"}:
                self.ledger.record_step_status(task_id, sid, "cancelled",
                    verification={"evidence": ["cancellation_requested"]}, attempts=0)
        task = self.ledger.get_task(task_id)
        if task.status in {TaskStatus.EXECUTING, TaskStatus.WAITING_FOR_APPROVAL,
                           TaskStatus.PENDING, TaskStatus.PARTIALLY_COMPLETED,
                           TaskStatus.FAILED}:
            self.ledger.transition(task_id, TaskStatus.CANCELLED)
