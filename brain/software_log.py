"""Small, append-only local log of Diya software and maintenance activity."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4

_LOCK = Lock()
_MAX_LOG_BYTES = 5 * 1024 * 1024
_MAX_RECENT_BYTES = 512 * 1024

# Only operational settings that are useful to an owner are tracked here.
# Credentials and personal integration settings must never enter this snapshot.
_TRACKED_SETTINGS = (
    ("Chat model", "llm_model"),
    ("Ollama address", "ollama_host"),
    ("Embedding backend", "embed_backend"),
    ("Embedding model", "embed_model"),
    ("SIE address", "sie_url"),
    ("Chunk size", "chunk_size"),
    ("Chunk overlap", "chunk_overlap"),
)


def log_path(settings) -> Path:
    return settings.raw_dir.parent / "software_log.jsonl"


def _configuration_path(settings) -> Path:
    return settings.raw_dir.parent / "software_config_snapshot.json"


def record_configuration_changes(settings) -> dict:
    """Compare safe runtime settings with the last API startup and log changes."""
    current = {label: str(getattr(settings, attribute))
               for label, attribute in _TRACKED_SETTINGS}
    path = _configuration_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)

    with _LOCK:
        try:
            previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        except (OSError, json.JSONDecodeError):
            previous = None

        if not isinstance(previous, dict):
            path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
            entry = {
                "id": uuid4().hex,
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "category": "configuration",
                "summary": "Configuration tracking started. Baseline recorded for "
                           + ", ".join(current),
            }
            _append_entry(settings, entry)
            return {"changed": False, "baseline": True, "entry": entry}

        changes = [f"{label}: {previous.get(label, '(unset)')} → {value}"
                   for label, value in current.items() if previous.get(label) != value]
        if not changes:
            return {"changed": False, "baseline": False, "entry": None}

        # Replace atomically so an interrupted write cannot corrupt the baseline.
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
        summary = "Configuration changed: " + "; ".join(changes)
        entry = {
            "id": uuid4().hex,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "category": "configuration",
            "summary": summary,
        }
        _append_entry(settings, entry)
        return {"changed": True, "baseline": False, "entry": entry}


def _append_entry(settings, entry: dict) -> None:
    path = log_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if path.stat().st_size > _MAX_LOG_BYTES:
        with path.open("rb") as stream:
            stream.seek(-_MAX_RECENT_BYTES, 2)
            stream.readline()  # discard a potentially partial first record
            tail = stream.read()
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(tail)
        temporary.replace(path)


def record(settings, category: str, summary: str) -> dict:
    entry = {
        "id": uuid4().hex,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "category": category,
        "summary": summary.strip(),
    }
    with _LOCK:
        _append_entry(settings, entry)
    return entry


def recent(settings, limit: int = 50) -> list[dict]:
    path = log_path(settings)
    if not path.exists():
        return []
    entries = []
    with _LOCK:
        try:
            with path.open("rb") as stream:
                stream.seek(0, 2)
                end = stream.tell()
                stream.seek(max(0, end - _MAX_RECENT_BYTES))
                if end > _MAX_RECENT_BYTES:
                    stream.readline()
                lines = stream.readlines()
                for line in lines[-max(1, min(limit, 500)):]:
                    try:
                        entry = json.loads(line.decode("utf-8"))
                    except (json.JSONDecodeError, TypeError, UnicodeDecodeError):
                        continue
                    if isinstance(entry, dict) and entry.get("summary"):
                        entries.append(entry)
        except OSError:
            return []
    return list(reversed(entries))
