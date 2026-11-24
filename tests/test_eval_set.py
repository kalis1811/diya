import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES_PATH = ROOT / "evals" / "prompts.jsonl"
RUNNER_PATH = ROOT / "scripts" / "run_diya_evals.py"


def _cases():
    return [json.loads(line) for line in
            CASES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]


def _runner():
    spec = importlib.util.spec_from_file_location("run_diya_evals", RUNNER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_check_case_accepts_a_clean_abstention():
    runner = _runner()
    case = {"id": "a", "expect": "abstain",
            "answer_contains": ["not in your documents"], "budget_ms": 10000}
    assert runner.check_case(
        case, 200, {"answer": "I don't know - that's not in your documents.",
                    "sources": [], "timing": {"tokens": 0}}, 10) == []
    leaked = runner.check_case(
        case, 200, {"answer": "I don't know - that's not in your documents.",
                    "sources": [{"file": "w.md", "snippet": "x"}],
                    "timing": {"tokens": 0}}, 10)
    assert any("sources" in failure for failure in leaked)
    modelled = runner.check_case(
        case, 200, {"answer": "I don't know - that's not in your documents.",
                    "sources": [], "timing": {"tokens": 9}}, 10)
    assert any("tokens" in failure for failure in modelled)


def test_eval_set_is_well_formed_and_large_enough():
    cases = _cases()
    assert len(cases) >= 30
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids))
    for case in cases:
        assert case["prompt"].strip()
        assert case["category"].strip()
        assert case["expect"] in {"deterministic", "rag", "model", "agent",
                                  "abstain"}
        assert int(case["budget_ms"]) > 0
        evidence = (case.get("answer_contains") or case.get("answer_contains_any")
                    or case.get("sources_any") or case.get("sources_all")
                    or (case.get("answer_not_contains") and case.get("answer_min_chars")))
        assert evidence, f"{case['id']} declares no checkable evidence"


def test_eval_set_covers_every_route_with_realistic_budgets():
    cases = _cases()
    assert {case["expect"] for case in cases} == {
        "deterministic", "rag", "model", "agent", "abstain"}
    categories = {case["category"] for case in cases}
    assert {"sentinel_status", "sentinel_agent", "knowledge_search",
            "knowledge_abstain"} <= categories
    deterministic = [case for case in cases if case["expect"] == "deterministic"]
    assert len(deterministic) >= 8
    # Stored-state answers must stay well under a second; the optional scan case
    # runs a real read-only scan, so its budget covers scan time instead.
    quick = [case for case in deterministic if not case.get("optional")]
    assert all(case["budget_ms"] <= 2000 for case in quick)
    abstain = [case for case in cases if case["expect"] == "abstain"]
    assert len(abstain) >= 5
    assert all("not in your documents" in case.get("answer_contains", [])
               for case in abstain)
    assert sum(1 for case in cases if case.get("optional")) <= 5


def test_every_rag_eval_measures_evidence_coverage():
    rag_cases = [case for case in _cases() if case["expect"] == "rag"]
    assert rag_cases
    for case in rag_cases:
        assert case["grounding_check"]["method"] == "lexical_overlap_v1"
        assert case["grounding_check"]["minimum_claims_checked"] >= 1


def test_check_case_accepts_a_clean_deterministic_answer():
    runner = _runner()
    case = {"id": "x", "expect": "deterministic",
            "answer_contains": ["hello"], "budget_ms": 1000}
    assert runner.check_case(case, 200,
                             {"answer": "Hello there", "timing": {"tokens": 0}},
                             10) == []


def test_check_case_flags_model_tokens_and_latency():
    runner = _runner()
    case = {"id": "x", "expect": "deterministic",
            "answer_contains": ["hello"], "budget_ms": 1000}
    failures = runner.check_case(
        case, 200, {"answer": "hello", "timing": {"tokens": 5}}, 1500)
    assert any("tokens" in failure for failure in failures)
    assert any("budget" in failure for failure in failures)


def test_check_case_requires_agent_tool_calls():
    runner = _runner()
    case = {"id": "a", "expect": "agent",
            "answer_contains_any": ["scan"], "budget_ms": 5000}
    without = runner.check_case(
        case, 200, {"answer": "No scan ran", "agent": {"tool_calls": []},
                    "timing": {"tokens": 0}}, 10)
    assert any("tool" in failure for failure in without)
    with_calls = runner.check_case(
        case, 200, {"answer": "Scan done", "agent": {"tool_calls": ["sentinel.scan"]},
                    "timing": {"tokens": 0}}, 10)
    assert with_calls == []


def test_check_case_matches_expected_source_files():
    runner = _runner()
    case = {"id": "r", "expect": "rag",
            "sources_any": ["notes.md"], "budget_ms": 5000}
    hit = runner.check_case(
        case, 200, {"answer": "notes", "timing": {"tokens": 4},
                    "sources": [{"file": "C:/docs/notes.md", "snippet": "x"}]}, 10)
    assert hit == []
    miss = runner.check_case(
        case, 200, {"answer": "", "timing": {"tokens": 0}, "sources": []}, 10)
    assert any("no sources" in failure for failure in miss)


def test_grounding_eval_requires_report_and_expected_claim_coverage():
    runner = _runner()
    case = {"id": "grounded", "expect": "rag", "budget_ms": 5000,
            "grounding_check": {"minimum_claims_checked": 2,
                                "method": "lexical_overlap_v1"}}
    body = {"answer": "one two", "timing": {"tokens": 10},
            "sources": [{"file": "notes.md", "snippet": "one two"}],
            "evidence_check": {"method": "lexical_overlap_v1",
                               "claims_checked": 2, "claims_matched": 1,
                               "claims_unmatched": 1}}
    assert runner.check_case(case, 200, body, 10) == []
    missing = {key: value for key, value in body.items() if key != "evidence_check"}
    assert any("missing evidence-check" in failure
               for failure in runner.check_case(case, 200, missing, 10))
    underchecked = {**body, "evidence_check": {**body["evidence_check"],
                                               "claims_checked": 1}}
    assert any("too few claims" in failure
               for failure in runner.check_case(case, 200, underchecked, 10))


def test_grounding_summary_reports_denominators_and_avoids_accuracy_claims():
    runner = _runner()
    summary = runner.summarize_evidence_checks([
        {"evidence_check": {"claims_checked": 4, "claims_matched": 3,
                            "claims_unmatched": 1}},
        {"evidence_check": {"claims_checked": 2, "claims_matched": 1,
                            "claims_unmatched": 1}},
        {"id": "no-check"},
    ])
    assert summary == {
        "assessment": "lexical_overlap_only_not_factual_accuracy",
        "responses_checked": 2,
        "claims_checked": 6,
        "claims_matched": 4,
        "claims_unmatched": 2,
        "lexical_match_ratio": 0.667,
    }


def test_check_case_requires_every_sources_all_entry():
    runner = _runner()
    case = {"id": "m", "expect": "rag",
            "sources_all": ["a.md", "b.md"], "budget_ms": 5000}
    partial = runner.check_case(
        case, 200, {"answer": "x", "timing": {"tokens": 1},
                    "sources": [{"file": "a.md", "snippet": "x"}]}, 10)
    assert any("b.md" in failure for failure in partial)
    both = runner.check_case(
        case, 200, {"answer": "x", "timing": {"tokens": 1},
                    "sources": [{"file": "a.md", "snippet": "x"},
                                {"file": "b.md", "snippet": "y"}]}, 10)
    assert both == []


def test_check_case_rejects_deflection_and_too_short_answers():
    runner = _runner()
    case = {"id": "open", "expect": "model", "budget_ms": 30000,
            "answer_not_contains": ["tell me what you're trying to achieve"],
            "answer_min_chars": 120}
    deflected = runner.check_case(
        case, 200, {"answer": "I'm here to help. Tell me what you're trying to achieve "
                              "and we can break it down together.", "timing": {"tokens": 20}}, 10)
    assert any("banned" in failure for failure in deflected)
    short = runner.check_case(
        case, 200, {"answer": "What do you want?", "timing": {"tokens": 5}}, 10)
    assert any("too short" in failure for failure in short)
    clean = runner.check_case(
        case, 200, {"answer": "Assuming your goal is to get Diya unstuck, here are three "
                              "moves. 1. Pick one deliverable for this week and write its "
                              "done condition. 2. Timebox a first slice to ninety minutes "
                              "today. 3. Review the result tomorrow and keep what moved.",
                    "timing": {"tokens": 90}}, 10)
    assert clean == []


def test_check_case_matches_pdf_source_with_page_suffix():
    # PDF chunks are cited as "name.pdf#p1"; the page suffix must not hide the file.
    runner = _runner()
    case = {"id": "r", "expect": "rag",
            "sources_any": ["candidate_resume.pdf"], "budget_ms": 5000}
    hit = runner.check_case(
        case, 200, {"answer": "resume", "timing": {"tokens": 4},
                    "sources": [{"file": "candidate_resume.pdf#p1", "snippet": "x"}]}, 10)
    assert hit == []


def test_select_cases_skips_external_and_honors_only():
    runner = _runner()
    cases = _cases()
    default = runner.select_cases(cases)
    assert all(not case.get("requires") for case in default)
    only = runner.select_cases(cases, only={"sentinel-findings"}, include_external=True)
    assert [case["id"] for case in only] == ["sentinel-findings"]
    external = runner.select_cases(cases, include_external=True)
    assert len(external) == len(cases)
