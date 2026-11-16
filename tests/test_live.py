from dataclasses import replace

import pytest

from brain.config import get_settings
from brain.engine import load_engine
from brain.ingest import run_ingest
from brain.model_readiness import check_runtime_models

def _live_models_ready() -> bool:
    settings = get_settings()
    return all(item.ready for item in check_runtime_models(settings))


pytestmark = pytest.mark.skipif(
    not _live_models_ready(),
    reason="Configured chat and embedding services must list their selected models")


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    """Use a disposable, known corpus instead of indexing the owner's files."""
    root = tmp_path_factory.mktemp("diya-live-model")
    settings = replace(
        get_settings(), raw_dir=root / "raw", index_path=root / "index")
    documents = settings.raw_dirs["docs"]
    documents.mkdir(parents=True)
    (documents / "getting_started.md").write_text(
        "The personal AI brain in this test uses an NVIDIA Nemotron chat model "
        "through Ollama. The test machine has 4096 MiB of graphics memory (VRAM).\n",
        encoding="utf-8",
    )
    run_ingest(settings)
    active = load_engine(settings)
    try:
        yield active
    finally:
        if active._qdrant is not None:
            active._qdrant.close()


def test_in_domain_answer_cites_source(engine):
    res = engine.query("What do my notes say powers the personal AI brain?")
    assert res.answer.strip()
    assert any("getting_started" in s.file for s in res.sources)


def test_general_question_uses_model_knowledge_without_matching_documents(engine):
    res = engine.query("What is the capital of France?")
    assert "paris" in res.answer.lower()


def test_mobile_game_recommendation_is_direct_without_local_file_citations(engine):
    res = engine.query("What is the best mobile game?")
    assert res.answer.startswith("My pick:")
    assert "trade-off:" in res.answer.lower()
    assert "?" not in res.answer
    assert res.sources == []


def test_introduces_herself_by_name(engine):
    res = engine.query("What is your name?")
    assert "Diya" in res.answer


def test_exact_number_query_finds_source(engine):
    res = engine.query("What do my notes say about my machine's VRAM?")
    assert res.answer  # non-empty
    assert res.sources  # at least one chunk retrieved


def test_deep_think_runs(engine):
    res = engine.query("What do my notes say powers the personal AI brain?", deep_think=True)
    assert res.answer  # non-empty when the model finishes thinking within budget
