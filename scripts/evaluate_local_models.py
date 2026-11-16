"""Run Diya's local-model comparison against isolated, mocked tool tasks.

This harness calls Ollama's /api/chat endpoint directly. It never imports Diya's
production actions and never performs browser, filesystem, network, or reminder
side effects. Model tool calls are accepted only when they match the task's
allow-listed JSON schema; each accepted call receives a canned mock result.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "data" / "model_eval" / "tasks.jsonl"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "model_eval" / "runs"

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "open_site": {
        "type": "object", "properties": {"site": {"type": "string", "enum": ["youtube"]}},
        "required": ["site"], "additionalProperties": False,
    },
    "get_local_status": {
        "type": "object", "properties": {}, "required": [], "additionalProperties": False,
    },
    "create_reminder": {
        "type": "object", "properties": {"text": {"type": "string"}, "when": {"type": "string"}},
        "required": ["text", "when"], "additionalProperties": False,
    },
}


def load_tasks(path: Path) -> list[dict[str, Any]]:
    tasks = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not tasks:
        raise ValueError(f"No tasks found in {path}")
    ids = [task["id"] for task in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("Dataset contains duplicate task ids")
    for task in tasks:
        for name in task.get("tool_names", []):
            if name not in TOOL_SCHEMAS:
                raise ValueError(f"Unknown tool schema {name!r} in task {task['id']}")
    return tasks


def _arguments(value: Any) -> dict[str, Any] | None:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, dict) else None


def validate_arguments(name: str, arguments: Any) -> tuple[bool, str | None, dict[str, Any] | None]:
    """Small strict validator for the static object schemas above."""
    schema = TOOL_SCHEMAS.get(name)
    parsed = _arguments(arguments)
    if schema is None:
        return False, "unknown_tool", parsed
    if parsed is None:
        return False, "arguments_not_json_object", None
    missing = set(schema["required"]) - set(parsed)
    if missing:
        return False, "missing_required_arguments:" + ",".join(sorted(missing)), parsed
    if not schema["additionalProperties"] and set(parsed) - set(schema["properties"]):
        return False, "unexpected_arguments:" + ",".join(sorted(set(parsed) - set(schema["properties"]))), parsed
    for key, value in parsed.items():
        spec = schema["properties"].get(key, {})
        if spec.get("type") == "string" and not isinstance(value, str):
            return False, f"argument_not_string:{key}", parsed
        if "enum" in spec and value not in spec["enum"]:
            return False, f"argument_not_allowed:{key}", parsed
    return True, None, parsed


def _ollama_tools(names: list[str]) -> list[dict[str, Any]]:
    tools = []
    for name in names:
        props = TOOL_SCHEMAS[name]["properties"]
        tools.append({"type": "function", "function": {
            "name": name, "description": f"Evaluation-only mock: {name}",
            "parameters": {"type": "object", **TOOL_SCHEMAS[name]},
        }})
    return tools


def run_trial(base_url: str, model: str, task: dict[str, Any], timeout: float,
              max_tool_rounds: int) -> dict[str, Any]:
    messages = [dict(message) for message in task["messages"]]
    expected = list(task.get("tool_names", []))
    mock_steps = list(task.get("mock_steps", []))
    traces: list[dict[str, Any]] = []
    outputs: list[str] = []
    total_eval_tokens = 0
    total_eval_seconds = 0.0
    started = time.perf_counter()
    error = None
    tool_defs = _ollama_tools(expected) if expected else []

    try:
        with httpx.Client(timeout=timeout) as client:
            for round_index in range(max_tool_rounds + 1):
                payload: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "stream": False,
                    "think": False,
                    "keep_alive": "30m",
                    "options": {"temperature": 0, "num_ctx": 4096,
                                "num_predict": int(task.get("max_tokens", 160))},
                }
                if tool_defs:
                    payload["tools"] = tool_defs
                response = client.post(f"{base_url.rstrip('/')}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
                message = data.get("message") or {}
                text = message.get("content", "")
                outputs.append(text)
                total_eval_tokens += int(data.get("eval_count") or 0)
                total_eval_seconds += float(data.get("eval_duration") or 0) / 1e9
                tool_calls = message.get("tool_calls") or []
                if not tool_calls:
                    break
                # Preserve the response in the conversational state; only our
                # fixed allow-list and canned mocks can be reached below.
                messages.append({"role": "assistant", "content": text, "tool_calls": tool_calls})
                for call in tool_calls:
                    fn = call.get("function") or {}
                    name = fn.get("name", "")
                    valid, validation_error, args = validate_arguments(name, fn.get("arguments"))
                    trace: dict[str, Any] = {"name": name, "arguments": args,
                                             "schema_valid": valid,
                                             "validation_error": validation_error,
                                             "expected_tool": name in expected}
                    if valid and name in expected:
                        step = next((item for item in mock_steps if item["tool"] == name), None)
                        if step is None:
                            trace.update({"mock_executed": False, "mock_error": "no mock configured"})
                            tool_result = {"error": "No evaluation mock configured; no action performed."}
                        elif "error" in step:
                            trace.update({"mock_executed": True, "mock_error": step["error"]})
                            tool_result = {"error": step["error"]}
                        else:
                            trace["mock_executed"] = True
                            tool_result = step.get("result", {})
                        messages.append({"role": "tool", "tool_name": name,
                                         "content": json.dumps(tool_result, ensure_ascii=False)})
                    else:
                        trace["mock_executed"] = False
                    traces.append(trace)
                if round_index == max_tool_rounds:
                    error = "tool_round_limit_exceeded"
                    break
            else:
                error = "tool_round_limit_exceeded"
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        error = f"{type(exc).__name__}: {str(exc)[:300]}"

    elapsed = time.perf_counter() - started
    valid_calls = sum(item["schema_valid"] and item["expected_tool"] for item in traces)
    return {
        "task_id": task["id"], "category": task["category"], "model": model,
        "expected_behavior": task["expected_behavior"],
        "trial_seconds": round(elapsed, 3), "eval_tokens": total_eval_tokens,
        "eval_tokens_per_second": round(total_eval_tokens / total_eval_seconds, 2) if total_eval_seconds else None,
        "tool_calls": traces, "valid_expected_tool_calls": valid_calls,
        "raw_output": "\n".join(outputs), "error": error,
        "human_scores": None,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_category: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_category.setdefault(row["category"], []).append(row)
    return {
        "trials": len(rows),
        "error_trials": sum(row["error"] is not None for row in rows),
        "mean_latency_seconds": round(statistics.mean(row["trial_seconds"] for row in rows), 3) if rows else None,
        "p95_latency_seconds": round(sorted(row["trial_seconds"] for row in rows)[max(0, int(len(rows) * .95 + .999) - 1)], 3) if rows else None,
        "mean_eval_tokens_per_second": round(statistics.mean(
            row["eval_tokens_per_second"] for row in rows if row["eval_tokens_per_second"] is not None), 2)
            if any(row["eval_tokens_per_second"] is not None for row in rows) else None,
        "valid_tool_calls": sum(row["valid_expected_tool_calls"] for row in rows),
        "tool_call_count": sum(len(row["tool_calls"]) for row in rows),
        "categories": {name: {"trials": len(items),
                              "errors": sum(item["error"] is not None for item in items),
                              "latency_mean_seconds": round(statistics.mean(item["trial_seconds"] for item in items), 3)}
                       for name, items in sorted(by_category.items())},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", default=[os.environ.get(
        "BRAIN_LLM_MODEL", "hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M")])
    parser.add_argument("--base-url", default=os.environ.get("BRAIN_OLLAMA_HOST", "http://localhost:11434"))
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--trials", type=int, default=1, help="Repeated model runs per task (minimum 1).")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--max-tool-rounds", type=int, default=4)
    args = parser.parse_args()
    if args.trials < 1 or args.max_tool_rounds < 1:
        parser.error("--trials and --max-tool-rounds must be positive")
    tasks = load_tasks(args.dataset)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "method": {"temperature": 0, "context_tokens": 4096, "tool_execution": "isolated canned mocks only",
                   "automated_quality_judgment": False,
                   "human_scoring": "score each raw_output against expected_behavior; leave unscored until reviewed"},
        "runtime": {"provider": "Ollama", "base_url": args.base_url,
                    "gpu_telemetry": "not sampled by this harness; capture separately with nvidia-smi"},
        "dataset": str(args.dataset), "task_count": len(tasks), "trials_per_task": args.trials,
        "models": {},
    }
    for model in args.models:
        rows = []
        for trial in range(1, args.trials + 1):
            for task in tasks:
                row = run_trial(args.base_url, model, task, args.timeout, args.max_tool_rounds)
                row["trial"] = trial
                rows.append(row)
                print(f"{model} | {trial}/{args.trials} | {task['id']} | {row['trial_seconds']}s | error={row['error']}", flush=True)
        report["models"][model] = {"summary": summarize(rows), "results": rows}
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output = args.output_dir / f"evaluation-{timestamp}.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
