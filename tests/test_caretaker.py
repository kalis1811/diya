import pytest
from datetime import datetime, timedelta, timezone

from brain.caretaker import (
    AutonomyLevel,
    CaretakerLedger,
    InvalidTransition,
    Task,
    TaskStatus,
)


def build_task(**overrides):
    values = {
        "objective": "Check service health",
        "scope": "Configured local service only",
        "planned_steps": ("health_check",),
        "autonomy": AutonomyLevel.OBSERVE,
    }
    values.update(overrides)
    return Task(**values)


@pytest.mark.parametrize("level", [AutonomyLevel.OBSERVE, AutonomyLevel.RECOMMEND])
def test_low_autonomy_never_executes_even_when_approval_is_claimed(level):
    assert not level.permits(user_approved=True)
    assert not level.permits(consequential=True, user_approved=True)


def test_consequential_action_needs_supervision_and_approval():
    assert AutonomyLevel.ROUTINE.permits(consequential=True, user_approved=True)
    assert not AutonomyLevel.SUPERVISED.permits(consequential=True)
    assert AutonomyLevel.SUPERVISED.permits(consequential=True, user_approved=True)


def test_completion_requires_verification_and_terminal_states_cannot_resume():
    task = build_task()
    task.transition(TaskStatus.RUNNING)
    task.record_step("health_check")
    with pytest.raises(ValueError, match="verified agent execution"):
        task.transition(TaskStatus.COMPLETED)
    task.execution_plan = ({"step_id": "health_check"},)
    task.step_statuses["health_check"] = "verified"
    task.step_verification["health_check"] = {"output_sha256": "a" * 64}
    task.transition(TaskStatus.COMPLETED, verification_evidence=("health endpoint returned 200",))
    with pytest.raises(InvalidTransition):
        task.transition(TaskStatus.RUNNING)


def test_approval_required_task_needs_explicit_confirmation_to_resume():
    task = build_task()
    task.transition(TaskStatus.APPROVAL_REQUIRED)
    with pytest.raises(PermissionError):
        task.transition(TaskStatus.RUNNING)
    task.transition(TaskStatus.RUNNING, user_approved=True)


def test_steps_must_be_planned_and_cannot_repeat():
    task = build_task()
    task.transition(TaskStatus.RUNNING)
    with pytest.raises(ValueError, match="not part of"):
        task.record_step("unplanned")
    task.record_step("health_check")
    with pytest.raises(ValueError, match="already recorded"):
        task.record_step("health_check")


def test_json_ledger_persists_state_and_metadata_only_events(tmp_path):
    path = tmp_path / "tasks.json"
    ledger = CaretakerLedger(path)
    task = ledger.create_task(build_task(objective="private task text", execution_plan=(
        {"step_id": "health_check", "tool_name": "health.read", "arguments": {}},)))
    ledger.transition(task.task_id, TaskStatus.RUNNING)
    ledger.record_step_status(task.task_id, "health_check", "verified",
        verification={"output_sha256": "b" * 64, "evidence": ["schema_valid", "non_empty"]})
    ledger.transition(
        task.task_id,
        TaskStatus.COMPLETED,
        verification_evidence=("verified locally",),
    )

    restored = CaretakerLedger(path)
    saved_task = restored.get_task(task.task_id)
    assert saved_task.status is TaskStatus.COMPLETED
    assert saved_task.verification_evidence == ("verified locally",)
    assert [event.event for event in restored.events] == [
        "task_created", "status:running", "step:verified", "status:completed"
    ]
    assert "private task text" not in path.read_text(encoding="utf-8").split('"events"')[1]


def test_policy_ceiling_can_reduce_but_never_increase_task_autonomy():
    ledger = CaretakerLedger()
    task = ledger.create_task(build_task(autonomy=AutonomyLevel.SUPERVISED))
    assert not ledger.authorize_action(
        task.task_id,
        consequential=True,
        user_approved=True,
        policy_level=AutonomyLevel.OBSERVE,
    )
    assert ledger.authorize_action(
        task.task_id,
        consequential=True,
        user_approved=True,
        policy_level=AutonomyLevel.SUPERVISED,
    )
    assert [event.event for event in ledger.events[-2:]] == [
        "action_denied", "action_authorized"
    ]


def test_task_can_be_deleted_with_its_audit_history(tmp_path):
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(build_task())
    assert ledger.delete_task(task.task_id)
    assert not ledger.events
    assert CaretakerLedger(tmp_path / "tasks.json").list_tasks() == ()


def test_failed_persistence_rolls_back_task_and_audit_mutation(tmp_path):
    ledger = CaretakerLedger()
    task = ledger.create_task(build_task())
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("block", encoding="utf-8")
    ledger.path = blocker / "tasks.json"

    with pytest.raises(OSError):
        ledger.transition(task.task_id, TaskStatus.RUNNING)

    assert ledger.get_task(task.task_id).status is TaskStatus.PENDING
    assert [event.event for event in ledger.events] == ["task_created"]


def test_due_reminder_is_explained_and_claimed_only_once(tmp_path):
    now = datetime.now(timezone.utc)
    ledger = CaretakerLedger(tmp_path / "tasks.json")
    task = ledger.create_task(build_task(remind_at=(now - timedelta(minutes=1)).isoformat()))

    nudges = ledger.claim_due_nudges(now)
    assert len(nudges) == 1
    assert nudges[0]["kind"] == "reminder"
    assert nudges[0]["task_id"] == task.task_id
    assert "scheduled reminder time" in nudges[0]["reason"]
    assert ledger.claim_due_nudges(now) == []
    assert CaretakerLedger(tmp_path / "tasks.json").claim_due_nudges(now) == []


def test_future_reminder_is_not_sent_early():
    now = datetime.now(timezone.utc)
    ledger = CaretakerLedger()
    ledger.create_task(build_task(remind_at=(now + timedelta(hours=1)).isoformat()))
    assert ledger.claim_due_nudges(now) == []


def test_approval_prompt_precedes_due_reminders():
    now = datetime.now(timezone.utc)
    ledger = CaretakerLedger()
    reminder = ledger.create_task(build_task(
        objective="Take a walk", remind_at=(now - timedelta(minutes=5)).isoformat()))
    approval = ledger.create_task(build_task(objective="Send the email"))
    ledger.transition(approval.task_id, TaskStatus.APPROVAL_REQUIRED)

    nudges = ledger.claim_due_nudges(now + timedelta(seconds=1))
    assert [item["kind"] for item in nudges] == ["approval", "reminder"]
    assert nudges[0]["task_id"] == approval.task_id
    assert nudges[1]["task_id"] == reminder.task_id


def test_reminder_times_must_be_timezone_aware():
    with pytest.raises(ValueError, match="include a timezone"):
        build_task(remind_at="2026-10-21T09:00:00")


@pytest.mark.parametrize("values", [
    {"objective": " "},
    {"scope": " "},
    {"planned_steps": ("duplicate", "duplicate")},
    {"planned_steps": ("a", "b"), "max_steps": 1},
    {"max_steps": 51},
])
def test_invalid_task_definitions_are_rejected(values):
    with pytest.raises(ValueError):
        build_task(**values)
