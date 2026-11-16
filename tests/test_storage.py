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
