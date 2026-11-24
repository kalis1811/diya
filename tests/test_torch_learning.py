from brain.torch_learning import (
    extract_feedback_examples,
    rank_feedback_examples,
    train_feedback_ranker,
)


def _example(number: int) -> dict:
    question = f"signal{number:02d} purpose{number:02d}"
    return {
        "id": f"example-{number}",
        "kind": "example",
        "scope": "question",
        "text": f"Question: {question}\nLiked answer style: Keep it clear for case {number}.",
    }


def test_feedback_training_uses_only_explicit_helpful_examples():
    records = [
        _example(1),
        {"id": "correction", "kind": "correction",
         "text": "Question: signal02 purpose02\nCorrection: fix this fact"},
        {"id": "fact", "kind": "fact", "text": "signal03 purpose03"},
        {"id": "malformed", "kind": "example", "text": "A saved answer without a question"},
    ]

    examples = extract_feedback_examples(records)

    assert [(item.memory_id, item.question) for item in examples] == [
        ("example-1", "signal01 purpose01")
    ]


def test_feedback_parser_accepts_diyaa_saved_same_line_format():
    records = [{
        "id": "same-line",
        "kind": "example",
        "scope": "question",
        "text": "Question: help me with CUDA Liked answer style: Explain it clearly.",
    }]

    examples = extract_feedback_examples(records)

    assert len(examples) == 1
    assert examples[0].question == "help me with CUDA"


def test_training_waits_for_enough_unique_labeled_examples(tmp_path):
    artifact = tmp_path / "ranker.pt"

    report = train_feedback_ranker([_example(i) for i in range(3)], artifact)

    assert report.status == "insufficient_data"
    assert report.examples == 3
    assert not artifact.exists()


def test_trained_ranker_promotes_only_matching_feedback_and_rejects_stale_model(tmp_path):
    records = [_example(i) for i in range(30)]
    artifact = tmp_path / "ranker.pt"

    report = train_feedback_ranker(records, artifact, device="cpu")

    assert report.status == "trained"
    assert report.examples == 30
    assert report.validation_questions >= 4
    assert report.model_top1 >= report.baseline_top1
    assert artifact.is_file()
    ranked = rank_feedback_examples("signal17 purpose17", records, artifact, limit=1)
    assert ranked == [records[17]["text"]]

    changed_records = records[:-1]
    assert rank_feedback_examples("signal17 purpose17", changed_records,
                                  artifact, limit=1) is None
