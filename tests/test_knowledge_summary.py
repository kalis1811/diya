import dataclasses
import json

import pytest

from brain.config import get_settings

from test_api import FakeEngine, make_client


def _client(tmp_path):
    docs = tmp_path / "raw" / "docs"
    docs.mkdir(parents=True)
    (docs / "notes.md").write_text("launch notes", encoding="utf-8")
    (docs / "resume.pdf").write_bytes(b"%PDF-1.4")
    settings = dataclasses.replace(get_settings(), raw_dir=tmp_path / "raw")
    return make_client(settings=settings, engine=FakeEngine())


@pytest.mark.parametrize("endpoint", ["/query", "/query/stream"])
def test_saved_knowledge_summary_lists_documents(tmp_path, endpoint):
    client = _client(tmp_path)
    response = client.post(
        endpoint,
        json={"question": "Summarize what you know from my saved knowledge."},
    )
    assert response.status_code == 200
    text = (response.json()["answer"] if endpoint == "/query" else response.text)
    assert "notes.md" in text
    assert "resume.pdf" in text
    assert "42 indexed chunks" in text
    assert "nothing relevant" not in text


def test_whats_in_my_knowledge_base_is_an_inventory_question(tmp_path):
    client = _client(tmp_path)
    response = client.post(
        "/query", json={"question": "What's in my knowledge base?"})
    assert response.status_code == 200
    body = response.json()
    answer = body["answer"]
    assert "uploaded documents" in answer
    assert "notes.md" in answer
    assert "resume.pdf" in answer
    assert body["timing"]["tokens"] == 0


def test_knowledge_base_definition_is_not_an_inventory_question(tmp_path):
    client = _client(tmp_path)
    response = client.post(
        "/query", json={"question": "What is a knowledge base?"})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"].startswith("The venue is the old library [chat.txt].")
    assert "unverified by those sources" in body["answer"]
    assert body["evidence_check"]["claims_unmatched"] > 0
