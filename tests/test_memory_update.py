from brain.memory import MemoryStore


def test_memory_update_preserves_identity_and_rejects_duplicates(tmp_path):
    store = MemoryStore(tmp_path / "memory.json")
    original = store.add("My office is in Chennai", "fact")
    updated = store.update(original["id"], "My office is in Coimbatore", "fact")
    assert updated["id"] == original["id"]
    assert updated["text"] == "My office is in Coimbatore"
    assert updated["created_at"] == original["created_at"]
    assert updated["updated_at"]
    other = store.add("My home is in Salem", "fact")
    try:
        store.update(other["id"], updated["text"], "fact")
    except ValueError as exc:
        assert "identical memory" in str(exc)
    else:
        raise AssertionError("duplicate updates should be rejected")
    assert store.update("missing", "some fact") is None
