from brain.semantic_memory import SemanticMemoryRetriever


def test_semantic_memory_ranks_with_provenance_and_confidence():
    vectors = {"trip": [1.0, 0.0], "travel plans": [0.9, 0.1], "favorite color": [0.0, 1.0]}
    retriever = SemanticMemoryRetriever(lambda text: vectors[text])
    results = retriever.retrieve("trip", [
        {"text": "favorite color", "created_at": "today"},
        {"text": "travel plans", "source": "user save"},
    ])
    assert results[0].memory["text"] == "travel plans"
    assert results[0].provenance == "user save"
    assert results[0].confidence == "high"


def test_summary_is_display_only_and_validates_dimensions():
    assert SemanticMemoryRetriever.summarize([{"text": "one"}]) == "- one"
    retriever = SemanticMemoryRetriever(lambda _text: [1.0])
    try:
        retriever.retrieve("x", [{"text": "y"}])
    except ValueError as exc:
        assert "dimensions" in str(exc)
