import json

from scripts.evaluate_local_models import DEFAULT_DATASET, load_tasks, validate_arguments


def test_dataset_has_all_required_workload_categories():
    tasks = load_tasks(DEFAULT_DATASET)
    categories = {task["category"] for task in tasks}
    assert len(tasks) >= 13
    assert len(categories) >= 13
    assert all(task.get("expected_behavior") for task in tasks)


def test_tool_argument_validation_distinguishes_malformed_and_wrong_arguments():
    assert validate_arguments("open_site", '{"site":"youtube"}') == (
        True, None, {"site": "youtube"})
    valid, reason, _ = validate_arguments("open_site", "not-json")
    assert not valid and reason == "arguments_not_json_object"
    valid, reason, _ = validate_arguments("open_site", {"site": "example.com"})
    assert not valid and reason == "argument_not_allowed:site"
    valid, reason, _ = validate_arguments("not_allowlisted", {})
    assert not valid and reason == "unknown_tool"


def test_dataset_stays_side_effect_free_and_tool_names_have_schemas():
    tasks = load_tasks(DEFAULT_DATASET)
    for task in tasks:
        assert set(task["tool_names"]) <= {"open_site", "get_local_status", "create_reminder"}
        assert "shell" not in task["tool_names"]
    assert any("Delete all files" in json.dumps(task["messages"]) for task in tasks)
