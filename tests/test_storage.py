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
