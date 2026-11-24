from types import SimpleNamespace

from brain.storage import BrainStorage


class FakeCursor(list):
    def __init__(self, rows):
        super().__init__(rows)
        self.requested_limit = None

    def sort(self, keys):
        for key, direction in reversed(keys):
            super().sort(key=lambda row: row[key], reverse=direction < 0)
        return self

    def limit(self, amount):
        self.requested_limit = amount
        result = FakeCursor(self[:amount])
        result.requested_limit = amount
        return result


def test_conversation_tail_queries_only_newest_bounded_messages():
    cursor = FakeCursor([
        {"_id": f"m{number}", "role": "user", "content": str(number),
         "created_at": f"2026-01-01T00:00:0{number}Z"}
        for number in range(1, 5)
    ])

    class Messages:
        def find(self, _query):
            return cursor

    class Conversations:
        def find_one(self, _query):
            return {"_id": "chat-1", "title": "chat", "created_at": "now",
                    "updated_at": "now", "message_count": 4}

    storage = BrainStorage.__new__(BrainStorage)
    storage._db = SimpleNamespace(messages=Messages(), conversations=Conversations())

    tail = storage.conversation_messages_tail("chat-1", 2)

    assert [message["id"] for message in tail] == ["m3", "m4"]
    assert [message["content"] for message in tail] == ["3", "4"]
    assert cursor.requested_limit == 2


def test_conversation_tail_returns_empty_for_nonpositive_limit():
    storage = BrainStorage.__new__(BrainStorage)
    storage._db = None
    assert storage.conversation_messages_tail("chat-1", 0) == []


class _Modes:
    def __init__(self, rows):
        self.rows = rows

    def find_one(self, query):
        return self.rows.get(query["_id"])


def _storage_with_modes(rows):
    storage = BrainStorage.__new__(BrainStorage)
    storage._db = SimpleNamespace(conversation_modes=_Modes(rows))
    return storage


def test_hacking_only_row_leaves_savage_unset_for_backfill():
    storage = _storage_with_modes({"c1": {"_id": "c1", "hacking": True}})
    assert storage.get_conversation_mode("c1") is None
    assert storage.get_conversation_hacking("c1") is True


def test_savage_only_row_leaves_hacking_unset():
    storage = _storage_with_modes({"c1": {"_id": "c1", "savage": True}})
    assert storage.get_conversation_mode("c1") is True
    assert storage.get_conversation_hacking("c1") is None


def test_mode_getters_return_none_without_a_row():
    storage = _storage_with_modes({})
    assert storage.get_conversation_mode("missing") is None
    assert storage.get_conversation_hacking("missing") is None


def test_owner_feedback_changes_invalidate_the_learned_ranker(tmp_path):
    storage = BrainStorage("", "diya", tmp_path / "memory.json")
    example = storage.add(
        "Question: How should I plan a trip?\nLiked answer style: Keep it concise.",
        "example", "question", "How should I plan a trip?",
    )
    artifact = tmp_path / "torch-feedback-ranker.pt"
    artifact.write_bytes(b"test checkpoint")

    storage.add("The owner lives in Chennai", "fact")
    assert artifact.exists()

    storage.update(example["id"],
                   "Question: How can I plan a weekend trip?\nLiked answer style: Keep it concise.",
                   "example", "question")
    assert not artifact.exists()

    artifact.write_bytes(b"test checkpoint")
    assert storage.delete(example["id"])
    assert not artifact.exists()


def test_liked_examples_keep_keyword_fallback_until_a_ranker_is_trained(tmp_path):
    storage = BrainStorage("", "diya", tmp_path / "memory.json")
    saved = storage.add(
        "Question: How should I plan a trip?\nLiked answer style: Give a short itinerary.",
        "example", "question", "How should I plan a trip?",
    )

    assert storage.liked_examples("Help me plan a trip", limit=1) == [saved["text"]]
