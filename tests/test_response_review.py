from types import SimpleNamespace

from brain.response_review import review_response


class FakeLLM:
    def __init__(self, text=None, error=None):
        self.text = text
        self.error = error
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        if self.error:
            raise self.error
        return SimpleNamespace(text=self.text, eval_count=17)


def test_review_runs_once_with_guidance_and_keeps_citations():
    llm = FakeLLM("Use `torch.cuda.is_available()` for availability. [Docs](https://pytorch.org/docs).")

    result = review_response(
        llm,
        question="How do I check CUDA?",
        draft="Use `torch.cuda.is_available`.",
        system_prompt="PERSONA\nCorrection: call the function.",
        sources=[{"file": "PyTorch", "snippet": "CUDA API",
                  "url": "https://pytorch.org/docs"}],
        keep_alive="10m",
    )

    assert result.reviewed is True
    assert "torch.cuda.is_available()" in result.answer
    assert result.tokens == 17
    messages, options = llm.calls[0]
    assert "Correction: call the function." in messages[0]["content"]
    assert "https://pytorch.org/docs" in messages[1]["content"]
    assert options["keep_alive"] == "10m"
    assert options["max_tokens"] == 1200


def test_review_falls_back_to_original_when_model_fails():
    llm = FakeLLM(error=RuntimeError("offline"))

    result = review_response(
        llm, question="Q", draft="Original answer", system_prompt="PERSONA")

    assert result.answer == "Original answer"
    assert result.reviewed is False


def test_review_rejects_output_that_drops_existing_citation():
    llm = FakeLLM("Revised answer without a source link.")

    result = review_response(
        llm, question="Q", draft="Answer [Docs](https://example.com/page).",
        system_prompt="PERSONA")

    assert result.answer == "Answer [Docs](https://example.com/page)."
    assert result.reviewed is False


def test_review_skips_empty_draft_without_calling_model():
    llm = FakeLLM("Should not be called")

    result = review_response(llm, question="Q", draft=" ", system_prompt="PERSONA")

    assert result.reviewed is False
    assert llm.calls == []
