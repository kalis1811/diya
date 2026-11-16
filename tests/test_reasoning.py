from brain.reasoning import ReasoningPipeline


def test_pipeline_retrieves_only_when_marked_and_records_confidence():
    calls = []
    pipeline = ReasoningPipeline(
        classify=lambda _q: "lookup",
        retrieve_rag=lambda q: calls.append(q) or ["source:doc#1"],
        generate=lambda ctx, _memory, rag: f"found {rag[0]} ({ctx.intent})")
    result = pipeline.run("according to my documents, what changed?")
    assert calls == ["according to my documents, what changed?"]
    assert result.verified is True
    assert result.context.confidence > 0.5


def test_pipeline_detects_empty_request_and_missing_memory():
    pipeline = ReasoningPipeline(retrieve_memory=lambda _q: [])
    empty = pipeline.run(" ")
    assert empty.context.missing_information == ("request",)
    personal = pipeline.run("what is my address?")
    assert personal.context.missing_information == ("relevant saved memory",)
    assert personal.context.confidence < 0.5


def test_pipeline_verification_records_conflicts_and_drops_confidence():
    pipeline = ReasoningPipeline()
    result = pipeline.run("compare these sources", execute=lambda _ctx: "answer",
        verify=lambda _value, _ctx: (False, ["source A", "source B"], ["conflicting dates"]))
    assert result.context.contradictions == ("conflicting dates",)
    assert result.context.confidence == 0.25
    assert result.verified is False


def test_pipeline_returns_safe_failure_on_execution_error():
    pipeline = ReasoningPipeline()
    result = pipeline.run("do the thing", execute=lambda _ctx: (_ for _ in ()).throw(RuntimeError()))
    assert result.verified is False
    assert "couldn't complete" in result.answer
