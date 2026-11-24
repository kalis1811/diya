from brain.evidence_check import (
    apply_evidence_check,
    check_answer_evidence,
    evidence_warning,
)


def test_source_wording_match_is_reported_without_claiming_verification():
    report = check_answer_evidence(
        "Phishing messages trick people into revealing passwords.",
        [{"file": "security.md", "snippet":
          "Phishing messages trick people into revealing passwords."}],
    )

    assert report["method"] == "lexical_overlap_v1"
    assert report["status"] == "matched"
    assert report["claims_checked"] == 1
    assert report["claims_matched"] == 1
    assert report["assessment"] == "lexical_overlap_only_not_entailment"
    assert evidence_warning(report) == ""


def test_unmatched_statement_is_flagged_as_unverified_in_answer():
    draft = "Phishing messages trick people into revealing passwords."
    answer, report = apply_evidence_check(
        draft,
        [{"file": "security.md", "snippet":
          "Phishing attacks often arrive by email."}],
    )

    assert report["status"] == "unmatched"
    assert report["claims_unmatched"] == 1
    assert "unverified by those sources" in answer
    assert "Phishing messages trick people into revealing passwords." in answer


def test_check_handles_multiple_claims_and_measures_partial_coverage():
    report = check_answer_evidence(
        "Phishing messages often arrive by email. The moon is made of cheese.",
        [{"file": "security.md", "snippet":
          "Phishing messages often arrive by email."}],
    )

    assert report["status"] == "partial"
    assert report["claims_checked"] == 2
    assert report["claims_matched"] == 1
    assert report["claims_unmatched"] == 1
    assert report["match_ratio"] == 0.5
    assert report["unmatched_claims"] == ["The moon is made of cheese."]


def test_no_sources_and_non_claim_text_are_not_marked_unsupported():
    assert check_answer_evidence("A general answer.", []) is None
    assert check_answer_evidence(
        "A general answer.", [{"snippet": "https://example.com/reference"}]) is None
    report = check_answer_evidence(
        "**Sources:**\n\n```python\nprint('hello')\n```",
        [{"file": "code.md", "snippet": "print('hello')"}],
    )
    assert report["status"] == "no_claims"
    assert report["claims_checked"] == 0
    assert report["match_ratio"] is None
    assert evidence_warning(report) == ""


def test_applying_evidence_check_twice_does_not_repeat_warning():
    answer, first = apply_evidence_check(
        "Mercury has a rocky surface and thin atmosphere.",
        [{"snippet": "Venus has a rocky surface."}],
    )
    repeated, second = apply_evidence_check(
        answer, [{"snippet": "Venus has a rocky surface."}])
    assert first == second
    assert repeated == answer
    assert repeated.count("**Evidence check:**") == 1


def test_numeric_only_answers_are_checked_as_claims():
    report = check_answer_evidence("42", [{"snippet": "The answer is 17."}])
    assert report["status"] == "unmatched"
    assert report["claims_checked"] == 1
    assert report["claims_unmatched"] == 1
