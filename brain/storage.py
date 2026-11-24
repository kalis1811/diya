"""Mongo-backed conversation and memory storage with a local memory fallback."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import logging
from pathlib import Path
from threading import Lock
from uuid import uuid4

from brain.memory import MemoryStore, infer_scope, memory_scope, scope_applies

_logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class BrainStorage:
    def __init__(self, uri: str, database: str, memory_path: Path):
        self._uri = uri
        self._database = database
        self._fallback = MemoryStore(memory_path)
        self._client = None
        self._db = None
        self.status = "local file fallback (MongoDB URI not configured)"
        if not uri:
            return
        self._connect()

    def _connect(self) -> None:
        if not self._uri:
            return
        try:
            from pymongo import MongoClient
            client = MongoClient(self._uri, serverSelectionTimeoutMS=1200,
                                connectTimeoutMS=1200)
            client.admin.command("ping")
            self._client = client
            self._db = client[self._database]
            self._db.memories.create_index([("kind", 1), ("text_key", 1)])
            self._db.conversations.create_index([("updated_at", -1)])
            self._db.messages.create_index([("conversation_id", 1), ("created_at", 1)])
            self._migrate_local_memories()
            self.status = f"MongoDB connected ({self._database})"
        except Exception as exc:
            self._db = None
            self._client = None
            self.status = f"MongoDB unavailable; using local memory fallback ({exc.__class__.__name__})"

    def refresh(self) -> None:
        """Retry an unavailable local MongoDB after it has been started."""
        if self._db is None and self._uri:
            self._connect()
        elif self._db is not None:
            try:
                self._client.admin.command("ping")
            except Exception as exc:
                self._db = None
                self._client = None
                self.status = f"MongoDB unavailable; using local memory fallback ({exc.__class__.__name__})"

    @property
    def mongo_ready(self) -> bool:
        return self._db is not None

    def _migrate_local_memories(self) -> None:
        """Copy existing file memories into MongoDB without deleting the source."""
        for item in self._fallback.get_all():
            key = item["text"].casefold()
            self._db.memories.update_one(
                {"kind": item["kind"], "text_key": key},
                {"$setOnInsert": {"_id": item["id"], "text": item["text"],
                                   "text_key": key, "kind": item["kind"],
                                   "scope": memory_scope(item),
                                   "created_at": item["created_at"]}}, upsert=True)

    @property
    def memories(self):
        return self

    def _invalidate_feedback_ranker(self) -> None:
        artifact = self._fallback.path.with_name("torch-feedback-ranker.pt")
        try:
            artifact.unlink(missing_ok=True)
        except OSError:
            _logger.warning("Could not remove stale PyTorch feedback ranker at %s.",
                            artifact, exc_info=True)

    def get_all(self) -> list[dict]:
        if self._db is None:
            return self._fallback.get_all()
        items = []
        for row in self._db.memories.find({}, {"text": 1, "kind": 1, "scope": 1,
                                               "created_at": 1}).sort("created_at", 1):
            item = {"id": row["_id"], "text": row["text"], "kind": row["kind"],
                    "scope": row.get("scope"), "created_at": row["created_at"]}
            item["scope"] = memory_scope(item)
            items.append(item)
        return items

    def preferences(self, question: str = "", limit: int = 8) -> list[str]:
        """Return global and topic-matched owner-approved response preferences."""
        if limit < 1:
            return []
        return [item["text"] for item in self.get_all()
                if item["kind"] == "preference"
                and scope_applies(memory_scope(item), question)][-limit:]

    def liked_examples(self, question: str, limit: int = 3) -> list[str]:
        """Return relevant liked answers for style guidance, not factual recall."""
        if limit < 1:
            return []
        records = self.get_all()
        from brain.torch_learning import rank_feedback_examples
        learned = rank_feedback_examples(
            question, records,
            self._fallback.path.with_name("torch-feedback-ranker.pt"), limit,
        )
        if learned is not None:
            return learned
        import re
        stop = {"the", "and", "for", "are", "but", "not", "you", "your", "with",
                "from", "that", "this", "what", "where", "when", "how", "can",
                "does", "have", "about", "question", "liked", "answer", "style"}
        terms = {word.casefold() for word in re.findall(r"[\w'-]+", question)
                 if len(word) > 2 and word.casefold() not in stop}
        ranked = []
        for position, item in enumerate(records):
            if item["kind"] != "example":
                continue
            scope = memory_scope(item)
            if scope.startswith("topic:") and not scope_applies(scope, question):
                continue
            words = {word.casefold() for word in re.findall(r"[\w'-]+", item["text"])
                     if len(word) > 2 and word.casefold() not in stop}
            overlap = len(terms & words)
            if overlap:
                ranked.append((overlap, position, item["text"]))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [text for _, _, text in ranked[:limit]]

    def add(self, text: str, kind: str = "fact", scope: str | None = None,
            question: str = "") -> dict:
        if self._db is None:
            result = self._fallback.add(text, kind, scope, question)
            if kind == "example":
                self._invalidate_feedback_ranker()
            return result
        text = " ".join(text.split())
        if not text:
            raise ValueError("Memory text must not be blank.")
        if len(text) > 2000:
            raise ValueError("A memory must be 2000 characters or fewer.")
        if kind not in {"fact", "preference", "correction", "example"}:
            raise ValueError("Memory kind must be fact, preference, correction, or example.")
        scope = infer_scope(text, kind, requested=scope, question=question)
        if kind == "preference" and scope == "question":
            scope = "global"
        key = text.casefold()
        duplicate = next((item for item in self.get_all()
                          if item["kind"] == kind and item["text"].casefold() == key
                          and memory_scope(item) == scope), None)
        if duplicate:
            return duplicate
        if self._db.memories.count_documents({}) >= 500:
            raise ValueError("Memory is full (500 items). Remove older items first.")
        item = {"_id": uuid4().hex, "text": text, "text_key": key,
                "kind": kind, "scope": scope, "created_at": _now()}
        self._db.memories.insert_one(item)
        if kind == "example":
            self._invalidate_feedback_ranker()
        return {"id": item["_id"], "text": text, "kind": kind,
                "scope": scope, "created_at": item["created_at"]}

    def delete(self, memory_id: str) -> bool:
        if self._db is None:
            target = next((item for item in self._fallback.get_all()
                           if item.get("id") == memory_id), None)
            deleted = self._fallback.delete(memory_id)
            if deleted and target and target.get("kind") == "example":
                self._invalidate_feedback_ranker()
            return deleted
        target = self._db.memories.find_one({"_id": memory_id}, {"kind": 1})
        deleted = self._db.memories.delete_one({"_id": memory_id}).deleted_count > 0
        if deleted and target and target.get("kind") == "example":
            self._invalidate_feedback_ranker()
        return deleted

    def update(self, memory_id: str, text: str, kind: str = "fact",
               scope: str | None = None) -> dict | None:
        if self._db is None:
            target = next((item for item in self._fallback.get_all()
                           if item.get("id") == memory_id), None)
            updated = self._fallback.update(memory_id, text, kind, scope)
            if updated and target and (target.get("kind") == "example" or kind == "example"):
                self._invalidate_feedback_ranker()
            return updated
        text = " ".join(text.split())
        if not text:
            raise ValueError("Memory text must not be blank.")
        if len(text) > 2000:
            raise ValueError("A memory must be 2000 characters or fewer.")
        if kind not in {"fact", "preference", "correction", "example"}:
            raise ValueError("Memory kind must be fact, preference, correction, or example.")
        scope = infer_scope(text, kind, requested=scope)
        if kind == "preference" and scope == "question":
            scope = "global"
        target = self._db.memories.find_one({"_id": memory_id})
        if target is None:
            return None
        key = text.casefold()
        duplicate = self._db.memories.find_one({"_id": {"$ne": memory_id},
            "kind": kind, "text_key": key, "scope": scope})
        if duplicate:
            raise ValueError("An identical memory already exists.")
        updated_at = _now()
        self._db.memories.update_one({"_id": memory_id}, {"$set": {
            "text": text, "text_key": key, "kind": kind, "scope": scope,
            "updated_at": updated_at}})
        if target.get("kind") == "example" or kind == "example":
            self._invalidate_feedback_ranker()
        return {"id": memory_id, "text": text, "kind": kind, "scope": scope,
                "created_at": target.get("created_at"), "updated_at": updated_at}

    def recall(self, question: str, limit: int = 8) -> list[dict]:
        if self._db is None:
            return self._fallback.recall(question, limit)
        import re
        stop = {"the", "and", "for", "are", "but", "not", "you", "your", "with", "from", "that", "this", "what", "where", "when", "how", "can", "does", "have", "about"}
        terms = {w.casefold() for w in re.findall(r"\w+", question)
                 if len(w) > 2 and w.casefold() not in stop}
        ranked = []
        for position, item in enumerate(self.get_all()):
            if item["kind"] == "example":
                continue
            scope = memory_scope(item)
            if item["kind"] == "preference" and not scope_applies(scope, question):
                continue
            if (item["kind"] == "correction" and scope.startswith("topic:")
                    and not scope_applies(scope, question)):
                continue
            words = {w.casefold() for w in re.findall(r"\w+", item["text"])
                     if len(w) > 2 and w.casefold() not in stop}
            overlap = len(terms & words)
            score = (1.0 + overlap if item["kind"] == "preference"
                     or (item["kind"] == "correction" and scope.startswith("topic:"))
                     else float(overlap))
            if score:
                ranked.append((score, position, item))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [item for _, _, item in ranked[:limit]]

    def create_conversation(self, title: str = "New conversation") -> dict:
        if self._db is None:
            raise RuntimeError(self.status)
        now = _now()
        item = {"_id": uuid4().hex, "title": title, "created_at": now,
                "updated_at": now, "preview": "", "message_count": 0}
        self._db.conversations.insert_one(item)
        return self._conversation_dict(item)

    @staticmethod
    def _conversation_dict(item: dict) -> dict:
        return {"id": item["_id"], "title": item["title"],
                "created_at": item["created_at"], "updated_at": item["updated_at"],
                "preview": item.get("preview", ""),
                "message_count": item.get("message_count", 0)}

    def list_conversations(self, limit: int = 40) -> list[dict]:
        if self._db is None:
            return []
        return [self._conversation_dict(row) for row in
                self._db.conversations.find().sort("updated_at", -1).limit(limit)]

    def get_conversation(self, conversation_id: str) -> dict | None:
        if self._db is None:
            return None
        row = self._db.conversations.find_one({"_id": conversation_id})
        return self._conversation_dict(row) if row else None

    def append_message(self, conversation_id: str, role: str, content: str,
                       sources: list[dict] | None = None) -> None:
        if self._db is None:
            return
        if role not in {"user", "assistant"}:
            raise ValueError("Invalid conversation role")
        now = _now()
        self._db.messages.insert_one({"_id": uuid4().hex,
                                      "conversation_id": conversation_id,
                                      "role": role, "content": content,
                                      "sources": sources or [], "created_at": now})
        title = content.strip().replace("\n", " ")[:64]
        self._db.conversations.update_one(
            {"_id": conversation_id},
            {"$set": {"updated_at": now, "preview": title},
             "$inc": {"message_count": 1}}, upsert=True)
        if role == "user":
            self._db.conversations.update_one(
                {"_id": conversation_id, "title": "New conversation"},
                {"$set": {"title": title or "New conversation"}})

    def conversation_messages(self, conversation_id: str) -> list[dict]:
        if self._db is None or self.get_conversation(conversation_id) is None:
            return []
        return [{"id": row["_id"], "role": row["role"], "content": row["content"],
                 "sources": row.get("sources", []), "created_at": row["created_at"]}
                for row in self._db.messages.find({"conversation_id": conversation_id})
                .sort("created_at", 1)]

    def conversation_messages_tail(self, conversation_id: str,
                                   limit: int) -> list[dict]:
        """Read only the newest messages needed for model context or turn state."""
        if limit < 1 or self._db is None:
            return []
        rows = list(self._db.messages.find({"conversation_id": conversation_id})
                    .sort([("created_at", -1), ("_id", -1)]).limit(limit))
        rows.reverse()
        return [{"id": row["_id"], "role": row["role"], "content": row["content"],
                 "sources": row.get("sources", []), "created_at": row["created_at"]}
                for row in rows]

    def delete_conversation(self, conversation_id: str) -> bool:
        if self._db is None:
            return False
        result = self._db.conversations.delete_one({"_id": conversation_id})
        if result.deleted_count:
            self._db.messages.delete_many({"conversation_id": conversation_id})
            self._db.conversation_modes.delete_one({"_id": conversation_id})
        return result.deleted_count > 0

    def get_conversation_mode(self, conversation_id: str) -> bool | None:
        """Return the persisted mode, or None when the conversation has no state."""
        if self._db is None:
            return None
        row = self._db.conversation_modes.find_one({"_id": conversation_id})
        if row is None or row.get("savage") is None:
            # A hacking-only row leaves savage unset so history backfill still
            # decides it on the next turn.
            return None
        return bool(row["savage"])

    def set_conversation_mode(self, conversation_id: str, savage: bool,
                              reason: str = "manual") -> bool:
        if self._db is None:
            return False
        self._db.conversation_modes.update_one(
            {"_id": conversation_id},
            {"$set": {"savage": bool(savage), "reason": reason, "updated_at": _now()}},
            upsert=True)
        return True

    def get_conversation_hacking(self, conversation_id: str) -> bool | None:
        """Return the persisted hacking-mode flag, or None when unset."""
        if self._db is None:
            return None
        row = self._db.conversation_modes.find_one({"_id": conversation_id})
        if row is None or row.get("hacking") is None:
            return None
        return bool(row["hacking"])

    def set_conversation_hacking(self, conversation_id: str, hacking: bool,
                                 reason: str = "manual") -> bool:
        if self._db is None:
            return False
        self._db.conversation_modes.update_one(
            {"_id": conversation_id},
            {"$set": {"hacking": bool(hacking), "hacking_reason": reason,
                      "updated_at": _now()}},
            upsert=True)
        return True


_STORAGE_LOCK = Lock()


@lru_cache(maxsize=4)
def _cached_storage(uri: str, database: str, memory_path: str) -> BrainStorage:
    return BrainStorage(uri, database, Path(memory_path))


def get_storage(settings) -> BrainStorage:
    with _STORAGE_LOCK:
        return _cached_storage(getattr(settings, "mongodb_uri", ""),
                               getattr(settings, "mongodb_database", "diya"),
                               str(settings.memory_path))
