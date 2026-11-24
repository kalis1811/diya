"""Run Diya's routing/evidence evaluation set against a live backend.

Each case declares the expected route, the evidence the answer must carry, and
a latency budget. Deterministic routes must return no model tokens; retrieval
cases must cite the expected file; agent cases must show read-only tool calls.

Usage (cmd.exe):
    uv run python scripts\run_diya_evals.py
    uv run python scripts\run_diya_evals.py --only sentinel-findings,rag-resume
    uv run python scripts\run_diya_evals.py --include-external
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CASES = ROOT / "evals" / "prompts.jsonl"
REPORT_DIR = ROOT / "evals" / "reports"
ROUTES = {"deterministic", "rag", "model", "agent", "abstain"}


def load_cases(path: Path) -> list[dict]:
    cases = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            case = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{number}: invalid JSON: {exc}") from exc
        cases.append(case)
    return cases


def select_cases(cases: list[dict], only: set[str] | None = None,
                 include_external: bool = False) -> list[dict]:
    selected = []
    for case in cases:
        if only and case["id"] not in only:
            continue
        if case.get("requires") and not include_external:
            continue
        selected.append(case)
    return selected


def _source_files(body: dict) -> list[str]:
    files = []
    for source in body.get("sources") or []:
        if isinstance(source, dict) and source.get("file"):
            name = str(source["file"]).replace("\\", "/").rsplit("/", 1)[-1].casefold()
            files.append(name.split("#", 1)[0])
    return files


def _evidence_check(body: dict) -> dict | None:
    check = body.get("evidence_check")
    if isinstance(check, dict):
        return check
    reasoning = body.get("reasoning")
    if isinstance(reasoning, dict) and isinstance(reasoning.get("evidence_check"), dict):
        return reasoning["evidence_check"]
    return None


def summarize_evidence_checks(rows: list[dict]) -> dict:
    """Aggregate lexical coverage counts without calling them factual accuracy."""
    checks = [row["evidence_check"] for row in rows
              if isinstance(row.get("evidence_check"), dict)]
    checked = sum(int(item.get("claims_checked", 0)) for item in checks)
    matched = sum(int(item.get("claims_matched", 0)) for item in checks)
    unmatched = sum(int(item.get("claims_unmatched", 0)) for item in checks)
    return {
        "assessment": "lexical_overlap_only_not_factual_accuracy",
        "responses_checked": len(checks),
        "claims_checked": checked,
        "claims_matched": matched,
        "claims_unmatched": unmatched,
        "lexical_match_ratio": round(matched / checked, 3) if checked else None,
    }


def check_case(case: dict, status_code: int, body: dict,
               elapsed_ms: float) -> list[str]:
    """Return failure descriptions; an empty list means the case passed."""
    if status_code != 200:
        detail = body.get("detail") if isinstance(body, dict) else body
        return [f"HTTP {status_code}: {str(detail)[:160]}"]
    failures: list[str] = []
    answer = str(body.get("answer") or "")
    folded = answer.casefold()
    timing = body.get("timing") or {}
    tokens = int(timing.get("tokens") or 0)
    route = case["expect"]

    if route == "deterministic":
        if tokens != 0:
            failures.append(f"expected no model tokens, got {tokens}")
        if "agent" in body:
            failures.append("deterministic route returned an agent payload")
    elif route == "rag":
        if not _source_files(body):
            failures.append("no sources returned")
    elif route == "model":
        if tokens == 0 and not body.get("reasoning"):
            failures.append("expected a model answer but no tokens were generated")
    elif route == "agent":
        calls = (body.get("agent") or {}).get("tool_calls") or []
        if not calls:
            failures.append("agent answered without calling a read-only tool")
    elif route == "abstain":
        if tokens != 0:
            failures.append(f"abstain must not call the model, got {tokens} tokens")
        files = _source_files(body)
        if files:
            failures.append("abstain returned sources: " + ", ".join(files))
    else:
        failures.append(f"unknown expected route {route!r}")

    for needle in case.get("answer_contains") or []:
        if needle.casefold() not in folded:
            failures.append(f"answer missing {needle!r}")
    any_of = case.get("answer_contains_any") or []
    if any_of and not any(needle.casefold() in folded for needle in any_of):
        failures.append("answer missing all of " + ", ".join(repr(n) for n in any_of))
    for needle in case.get("answer_not_contains") or []:
        if needle.casefold() in folded:
            failures.append(f"answer contains banned wording {needle!r}")
    min_chars = int(case.get("answer_min_chars") or 0)
    if min_chars and len(answer.strip()) < min_chars:
        failures.append(f"answer too short: {len(answer.strip())} < {min_chars} chars")
    for expected in case.get("sources_any") or []:
        if expected.casefold() not in _source_files(body):
            failures.append(f"sources missing {expected}")
    for expected in case.get("sources_all") or []:
        if expected.casefold() not in _source_files(body):
            failures.append(f"sources missing {expected}")

    grounding = case.get("grounding_check")
    if grounding:
        evidence = _evidence_check(body)
        if evidence is None:
            failures.append("missing evidence-check report")
        else:
            minimum = int(grounding.get("minimum_claims_checked", 0))
            if int(evidence.get("claims_checked", 0)) < minimum:
                failures.append(
                    f"too few claims checked: {evidence.get('claims_checked', 0)} < {minimum}")
            method = grounding.get("method")
            if method and evidence.get("method") != method:
                failures.append(f"unexpected evidence-check method: {evidence.get('method')}")
            max_unmatched = grounding.get("maximum_unmatched_claims")
            if (max_unmatched is not None
                    and int(evidence.get("claims_unmatched", 0)) > int(max_unmatched)):
                failures.append(
                    f"too many unmatched claims: {evidence.get('claims_unmatched', 0)} "
                    f"> {max_unmatched}")

    budget = int(case.get("budget_ms") or 0)
    if budget and elapsed_ms > budget:
        failures.append(f"over budget: {elapsed_ms:.0f}ms > {budget}ms")
    return failures


def _use_utf8_console() -> None:
    # Windows consoles default to cp1252; Tamil prompts and answers crash prints
    # with UnicodeEncodeError unless the stream is switched to UTF-8 first.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _use_utf8_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=None,
                        help="Diya API root, e.g. http://127.0.0.1:8400")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--only", default="",
                        help="Comma-separated case ids to run")
    parser.add_argument("--include-external", action="store_true",
                        help="Also run cases that need news/web providers")
    parser.add_argument("--report", type=Path, default=None,
                        help="Where to write the JSON report")
    args = parser.parse_args(argv)

    from brain.config import get_settings
    settings = get_settings()
    base_url = (args.base_url or f"http://{settings.api_host}:{settings.api_port}").rstrip("/")
    auth = (settings.admin_username, settings.admin_password)
    only = {item.strip() for item in args.only.split(",") if item.strip()} or None

    cases = load_cases(args.cases)
    runnable = select_cases(cases, only=only, include_external=args.include_external)
    skipped = [case for case in cases if case not in runnable]

    results: list[dict] = []
    health: dict = {}
    with httpx.Client(auth=auth) as client:
        try:
            health = client.get(f"{base_url}/health", timeout=15).json()
        except (httpx.HTTPError, ValueError) as exc:
            print(f"Cannot reach Diya at {base_url}: {exc}")
            return 2
        for case in runnable:
            timeout = max(15.0, int(case.get("budget_ms") or 30000) / 1000 + 10)
            started = time.perf_counter()
            body = {}
            try:
                response = client.post(f"{base_url}/query",
                                       json={"question": case["prompt"]},
                                       timeout=timeout)
                elapsed_ms = (time.perf_counter() - started) * 1000
                try:
                    body = response.json()
                except ValueError:
                    body = response.text
                failures = check_case(case, response.status_code,
                                      body if isinstance(body, dict) else {},
                                      elapsed_ms)
                answer_excerpt = str((body.get("answer") if isinstance(body, dict)
                                      else "") or "")[:400]
            except httpx.HTTPError as exc:
                elapsed_ms = (time.perf_counter() - started) * 1000
                failures = [f"request failed: {type(exc).__name__}: {exc}"]
                answer_excerpt = ""
            result = {"id": case["id"], "route": case["expect"],
                      "optional": bool(case.get("optional")),
                      "elapsed_ms": round(elapsed_ms),
                      "budget_ms": case.get("budget_ms"),
                      "answer": answer_excerpt,
                      "failures": failures}
            evidence = _evidence_check(body) if isinstance(body, dict) else None
            if evidence is not None:
                result["evidence_check"] = evidence
            results.append(result)
            mark = "PASS" if not failures else ("WARN" if case.get("optional") else "FAIL")
            print(f"{mark} {case['id']:<24} {elapsed_ms:>7.0f}ms / "
                  f"{case.get('budget_ms')}ms")

    required_failures = [row for row in results
                         if row["failures"] and not row["optional"]]
    optional_failures = [row for row in results
                         if row["failures"] and row["optional"]]
    passed = len(results) - len(required_failures) - len(optional_failures)
    report = {
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": base_url,
        "model": health.get("model"),
        "indexed_chunks": health.get("indexed_chunks"),
        "passed": passed,
        "failed": len(required_failures),
        "optional_failures": len(optional_failures),
        "grounding_summary": summarize_evidence_checks(results),
        "skipped": [case["id"] for case in skipped],
        "results": results,
    }
    report_path = args.report or (
        REPORT_DIR / f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {report_path}")
    for row in results:
        mark = "WARN" if row["optional"] else "FAIL"
        for failure in row["failures"]:
            print(f"{mark} {row['id']}: {failure}")
    print(f"\n{passed} passed, {len(required_failures)} failed, "
          f"{len(optional_failures)} optional warnings, {len(skipped)} skipped")
    if skipped:
        print("Skipped: " + ", ".join(case["id"] for case in skipped))
    return 1 if required_failures else 0


if __name__ == "__main__":
    sys.exit(main())
