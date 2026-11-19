"""Assessment orchestration: authorization, scope, execution, persistence."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from brain.sentinel.scanning.scope import (
    ScopeError,
    validate_host_target,
    validate_path_target,
)
from brain.sentinel.scanning.tools import run_tool
from brain.sentinel.store import SentinelStore

_PATH_TOOLS = {"semgrep", "trivy", "yara"}


class AssessmentManager:
    def __init__(self, store: SentinelStore, runner=None):
        self.store = store
        self._runner = runner

    def run(self, *, tool: str, target: str, config: str | None = None,
            authorized: bool = False) -> dict:
        if not authorized:
            raise ScopeError(
                "Explicit authorization is required: only test systems you own "
                "or have written permission to test")
        name = str(tool or "").strip().casefold()
        if name in _PATH_TOOLS:
            validated = validate_path_target(target)
        else:
            validated = validate_host_target(target, allowlist=self.store.is_allowed)
        result = run_tool(name, validated, config=config, runner=self._runner)
        record = {
            "id": uuid4().hex, "tool": name, "target": validated,
            "config": str(config or ""), "status": result["status"],
            "detail": result.get("detail", ""),
            "findings": result["findings"],
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        self.store.save_assessment(record)
        return record

    def list(self, limit: int = 20) -> list[dict]:
        return self.store.assessments(limit=limit)

    def get(self, assessment_id: str) -> dict | None:
        return self.store.get_assessment(assessment_id)
