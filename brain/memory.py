"""Small, user-controlled long-term memory for facts and corrections."""

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from threading import Lock
from uuid import uuid4

_WRITE_LOCK = Lock()
_WORD_RE = re.compile(r"[\w'-]+", re.UNICODE)
_STOPWORDS = frozenset(
    "a an and are as at be been but by did do does for from has have how i in is "
    "it its my of on or that the their them this to was we were what when where "
    "which who why with you your".split())
_REMEMBER_RE = re.compile(
    r"^\s*(?:please\s+)?(?:remember(?:\s+that)?|don't\s+forget(?:\s+that)?)\s+(.+?)\s*[.!?]*\s*$",
    re.IGNORECASE)
_PREFERENCE_COMMAND_RE = re.compile(
    r"^\s*(?:i\s+prefer\b.+|please\s+(?:answer|explain|write)\b.+|"
    r"i\s+like\b.+\b(?:answers?|responses?|explanations?|style|tone|format|details?|steps?)\b|"
    r"for\s+(?:science|study|writing|coding|math|work|health|cooking|travel)\b"
    r".{0,80}\b(?:answers?|responses?|explanations?|topics?|questions?)\b"
    r"\s*[,;:]\s*(?:please\s+)?(?:begin|start|use|include|keep|answer|explain|write|avoid)\b)"
    r"\s*[.!?]*\s*$",
    re.IGNORECASE,
)
_TOPIC_KEYWORDS = {
    "science": {"science", "photosynthesis", "evaporation", "condensation", "gravity",
                "physics", "chemistry", "biology", "molecule", "atom", "energy"},
    "study": {"study", "studying", "school", "exam", "exams", "homework", "focus",
              "pomodoro", "revision", "learning"},
    "writing": {"writing", "rewrite", "essay", "grammar", "wording", "paragraph",
                "email", "draft"},
    "coding": {"coding", "code", "python", "dart", "flutter", "debug", "programming",
               "function", "api"},
    "math": {"math", "maths", "equation", "algebra", "geometry", "calculate"},
    "work": {"work", "career", "job", "meeting", "project", "resume", "interview"},
    "health": {"health", "exercise", "fitness", "sleep", "nutrition", "symptom"},
    "cooking": {"cooking", "recipe", "cook", "bake", "ingredient"},
    "travel": {"travel", "trip", "flight", "hotel", "vacation", "itinerary"},
}
_SCOPED_TEXT_RE = re.compile(
    r"\bfor\s+(science|study|writing|coding|math|work|health|cooking|travel)\b"
    r"(?:\s+(?:answers?|responses?|explanations?|topics?|questions?))?\s*[,;:]",
    re.IGNORECASE,
)
MAX_MEMORIES = 500
MAX_MEMORY_CHARS = 2000


def parse_remember_command(text: str) -> str | None:
    match = _REMEMBER_RE.match(text)
    if not match:
        return None
    memory = match.group(1).strip()
    return memory if memory else None


def inferred_kind(text: str) -> str:
    return "preference" if _PREFERENCE_COMMAND_RE.match(text) else "fact"


def topics_for_question(question: str) -> set[str]:
    terms = {word.casefold() for word in _WORD_RE.findall(question)}
    return {topic for topic, keywords in _TOPIC_KEYWORDS.items() if terms & keywords}


def infer_scope(text: str, kind: str, *, requested: str | None = None,
                question: str = "") -> str:
    """Resolve a learned item to global, topic, or one-question scope."""
    if requested == "global":
        return "global"
    if requested == "question":
        return "question"
    if requested == "topic":
        topics = topics_for_question(question)
        return f"topic:{sorted(topics)[0]}" if topics else "question"
    if requested and requested.startswith("topic:"):
        topic = requested.partition(":")[2].strip().casefold()
        if topic in _TOPIC_KEYWORDS:
            return f"topic:{topic}"

    scoped = _SCOPED_TEXT_RE.search(text)
    if scoped:
        return f"topic:{scoped.group(1).casefold()}"
    if kind == "preference":
        return "global"
    if kind == "correction":
        return "question"
    topics = topics_for_question(question)
    return f"topic:{sorted(topics)[0]}" if topics else "question"


def scope_applies(scope: str, question: str) -> bool:
    if scope == "global":
        return True
    if scope.startswith("topic:"):
        return scope.partition(":")[2] in topics_for_question(question)
    return False


def memory_scope(item: dict) -> str:
    """Read explicit scopes and infer sensible defaults for pre-scope memories."""
    scope = item.get("scope")
    if scope in {"global", "question"} or (
        isinstance(scope, str) and scope.startswith("topic:")
        and scope.partition(":")[2] in _TOPIC_KEYWORDS
    ):
        return scope
    return infer_scope(item.get("text", ""), item.get("kind", "fact"))


def parse_preference_command(text: str) -> str | None:
    """Accept clear first-person style preferences as explicit learning input."""
    value = " ".join(text.split())
    return value if len(value) <= MAX_MEMORY_CHARS and _PREFERENCE_COMMAND_RE.match(value) else None


class MemoryStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def get_all(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (json.JSONDecodeError, OSError) as e:
            raise RuntimeError(f"Could not read personal memory at {self.path}: {e}") from e
        if not isinstance(data, list):
            raise RuntimeError(f"Personal memory at {self.path} is not a list.")
        records = [item for item in data if isinstance(item, dict) and
                   isinstance(item.get("text"), str) and item.get("kind") in
                   {"fact", "preference", "correction", "example"}]
        for item in records:
            item["scope"] = memory_scope(item)
        return records

    def preferences(self, question: str = "", limit: int = 8) -> list[str]:
        """Return global and topic-matched owner-approved style preferences."""
        if limit < 1:
            return []
        return [item["text"] for item in self.get_all()
                if item["kind"] == "preference"
                and scope_applies(memory_scope(item), question)][-limit:]

    def liked_examples(self, question: str, limit: int = 3) -> list[str]:
        """Return relevant user-approved answer examples for style imitation only."""
        terms = {word.casefold() for word in _WORD_RE.findall(question)
                 if len(word) > 2 and word.casefold() not in _STOPWORDS}
        ranked = []
        for position, item in enumerate(self.get_all()):
            if item["kind"] != "example":
                continue
            scope = memory_scope(item)
            if scope.startswith("topic:") and not scope_applies(scope, question):
                continue
            example_terms = {word.casefold() for word in _WORD_RE.findall(item["text"])
                             if len(word) > 2 and word.casefold() not in _STOPWORDS}
            overlap = len(terms & example_terms)
            if overlap:
                ranked.append((overlap, position, item["text"]))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [text for _, _, text in ranked[:max(0, limit)]]

    def add(self, text: str, kind: str = "fact", scope: str | None = None,
            question: str = "") -> dict:
        text = " ".join(text.split())
        if not text:
            raise ValueError("Memory text must not be blank.")
        if len(text) > MAX_MEMORY_CHARS:
            raise ValueError(f"A memory must be {MAX_MEMORY_CHARS} characters or fewer.")
        if kind not in {"fact", "preference", "correction", "example"}:
            raise ValueError("Memory kind must be fact, preference, correction, or example.")
        scope = infer_scope(text, kind, requested=scope, question=question)
        if kind == "preference" and scope == "question":
            scope = "global"
        with _WRITE_LOCK:
            records = self.get_all()
            duplicate = next((item for item in records
                              if item["kind"] == kind and
                              item["text"].casefold() == text.casefold() and
                              memory_scope(item) == scope), None)
            if duplicate:
                return duplicate
            if len(records) >= MAX_MEMORIES:
                raise ValueError(f"Memory is full ({MAX_MEMORIES} items). Remove older items first.")
            record = {"text": text, "kind": kind, "scope": scope,
                      "id": uuid4().hex,
                      "created_at": datetime.now(timezone.utc).isoformat()}
            records.append(record)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(self.path.suffix + ".tmp")
            temp.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            temp.replace(self.path)
            return record

    def delete(self, memory_id: str) -> bool:
        with _WRITE_LOCK:
            records = self.get_all()
            remaining = [item for item in records if item.get("id") != memory_id]
            if len(remaining) == len(records):
                return False
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(self.path.suffix + ".tmp")
            temp.write_text(json.dumps(remaining, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            temp.replace(self.path)
            return True

    def update(self, memory_id: str, text: str, kind: str = "fact",
               scope: str | None = None) -> dict | None:
        text = " ".join(text.split())
        if not text:
            raise ValueError("Memory text must not be blank.")
        if len(text) > MAX_MEMORY_CHARS:
            raise ValueError(f"A memory must be {MAX_MEMORY_CHARS} characters or fewer.")
        if kind not in {"fact", "preference", "correction", "example"}:
            raise ValueError("Memory kind must be fact, preference, correction, or example.")
        scope = infer_scope(text, kind, requested=scope)
        if kind == "preference" and scope == "question":
            scope = "global"
        with _WRITE_LOCK:
            records = self.get_all()
            target = next((item for item in records if item.get("id") == memory_id), None)
            if target is None:
                return None
            duplicate = next((item for item in records if item.get("id") != memory_id
                              and item["kind"] == kind and item["text"].casefold() == text.casefold()
                              and memory_scope(item) == scope), None)
            if duplicate:
                raise ValueError("An identical memory already exists.")
            target.update(text=text, kind=kind, scope=scope,
                          updated_at=datetime.now(timezone.utc).isoformat())
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(self.path.suffix + ".tmp")
            temp.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            temp.replace(self.path)
            return target

    def recall(self, question: str, limit: int = 8) -> list[dict]:
        records = self.get_all()
        terms = {word.casefold() for word in _WORD_RE.findall(question)
                 if len(word) > 2 and word.casefold() not in _STOPWORDS}
        ranked = []
        for position, item in enumerate(records):
            memory_terms = {word.casefold() for word in _WORD_RE.findall(item["text"])
                            if len(word) > 2 and word.casefold() not in _STOPWORDS}
            overlap = len(terms & memory_terms)
            scope = memory_scope(item)
            if item["kind"] == "preference" and scope_applies(scope, question):
                # Global and topic-matched preferences guide communication style.
                score = 1.0 + overlap
            elif item["kind"] == "preference":
                continue
            elif item["kind"] == "example":
                continue
            elif item["kind"] == "correction" and scope.startswith("topic:"):
                if not scope_applies(scope, question):
                    continue
                score = 1.0 + overlap
            elif overlap:
                score = float(overlap)
            else:
                continue
            ranked.append((score, position, item))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [item for _, _, item in ranked[:limit]]
