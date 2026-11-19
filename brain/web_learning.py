"""Archive user-requested web research into Diya's searchable knowledge base."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse


WEB_TRAINING_THRESHOLD_BYTES = 250_000_000
_ARCHIVE_MARKER = "\n\n---\n\n"
_STATE_LOCK = Lock()


def _state_path(settings) -> Path:
    return settings.raw_dir.parent / "web_learning.json"


def _archive_dir(settings) -> Path:
    return settings.raw_dirs["web"] / "diya-research"


def _read_body(path: Path) -> str:
    content = path.read_text(encoding="utf-8")
    return content.partition(_ARCHIVE_MARKER)[2]


def _load_state(settings) -> dict:
    path = _state_path(settings)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("indexed_unique_text_bytes", 0)
    return data


def _save_state(settings, state: dict) -> None:
    path = _state_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    temp.replace(path)


def _archive_stats(folder: Path, state: dict) -> tuple[int, int]:
    """Use persisted totals, scanning only for initial migration or file-count changes."""
    paths = list(folder.glob("*.md")) if folder.exists() else []
    if ("archived_unique_text_bytes" not in state
            or state.get("archive_file_count") != len(paths)):
        total = sum(len(_read_body(path).encode("utf-8")) for path in paths)
        state["archived_unique_text_bytes"] = total
        state["archive_file_count"] = len(paths)
    return int(state.get("archived_unique_text_bytes", 0)), len(paths)


def archive_research_sources(settings, sources) -> tuple[int, int]:
    """Save new full-page text once; return (new bytes, archived total bytes)."""
    folder = _archive_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    with _STATE_LOCK:
        state = _load_state(settings)
        archived_bytes, file_count = _archive_stats(folder, state)
        new_bytes = 0
        new_files = 0
        for source in sources:
            quality_tier = getattr(source, "quality_tier", "general")
            source_text = getattr(source, "text", "")
            source_url = getattr(source, "url", "")
            if quality_tier in {"search-result-snippet", "aggregator-metadata"}:
                continue
            body = " ".join(source_text.split())
            if len(body) < 100 or not source_url.startswith("https://"):
                continue
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            target = folder / f"{digest}.md"
            if target.exists():
                continue
            title = " ".join(getattr(source, "title", "").split())[:500] or "Web research source"
            domain = urlparse(source_url).hostname or "unknown"
            document = (f"# {title}\n\nSource: {source_url}\nDomain: {domain}\n"
                        f"Source tier: {quality_tier}{_ARCHIVE_MARKER}{body}\n")
            temp = target.with_suffix(".tmp")
            temp.write_text(document, encoding="utf-8")
            temp.replace(target)
            new_bytes += len(body.encode("utf-8"))
            new_files += 1
        archived_bytes += new_bytes
        file_count += new_files
        state["archived_unique_text_bytes"] = archived_bytes
        state["archive_file_count"] = file_count
        _save_state(settings, state)
        return new_bytes, archived_bytes


def archive_research_note(settings, query: str, summary: str,
                          citations: list[dict]) -> tuple[int, int]:
    """Archive only the concise answer Diya used, with links to its cited sources."""
    summary = " ".join(summary.split())
    if not summary:
        return 0, learning_status(settings)["indexed_unique_text_bytes"]
    source_lines = []
    for item in citations:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url", ""))
        title = " ".join(str(item.get("title", "Web source")).split())[:300]
        if url.startswith("https://"):
            source_lines.append(f"- [{title}]({url})")
    if not source_lines:
        return 0, learning_status(settings)["indexed_unique_text_bytes"]
    body = (
        f"Question: {' '.join(query.split())[:1000]}\n\n"
        f"Research summary: {summary[:12000]}\n\n"
        "Cited sources:\n" + "\n".join(source_lines[:10])
    )
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    folder = _archive_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    with _STATE_LOCK:
        state = _load_state(settings)
        archived_bytes, file_count = _archive_stats(folder, state)
        target = folder / f"{digest}.md"
        if target.exists():
            return 0, archived_bytes
        document = (
            f"# Web research note: {' '.join(query.split())[:300]}\n"
            f"Source tier: cited research summary{_ARCHIVE_MARKER}{body}\n"
        )
        temp = target.with_suffix(".tmp")
        temp.write_text(document, encoding="utf-8")
        temp.replace(target)
        new_bytes = len(body.encode("utf-8"))
        archived_bytes += new_bytes
        state["archived_unique_text_bytes"] = archived_bytes
        state["archive_file_count"] = file_count + 1
        _save_state(settings, state)
        return new_bytes, archived_bytes


def mark_indexed_web_text(settings) -> int:
    """Record unique archived text after a successful incremental index refresh."""
    folder = _archive_dir(settings)
    with _STATE_LOCK:
        state = _load_state(settings)
        total, file_count = _archive_stats(folder, state)
        state["indexed_unique_text_bytes"] = total
        state["archive_file_count"] = file_count
        _save_state(settings, state)
        return total


def learning_status(settings) -> dict[str, int | bool]:
    state = _load_state(settings)
    indexed_bytes = max(0, int(state.get("indexed_unique_text_bytes", 0)))
    return {
        "indexed_unique_text_bytes": indexed_bytes,
        "threshold_bytes": WEB_TRAINING_THRESHOLD_BYTES,
        "threshold_reached": indexed_bytes >= WEB_TRAINING_THRESHOLD_BYTES,
        "training_prompted": state.get("training_prompted") is True,
    }


def claim_training_prompt(settings) -> str | None:
    """Return the threshold question once, after the indexed corpus reaches it."""
    with _STATE_LOCK:
        state = _load_state(settings)
        indexed_bytes = max(0, int(state.get("indexed_unique_text_bytes", 0)))
        if (indexed_bytes < WEB_TRAINING_THRESHOLD_BYTES
                or state.get("training_prompted") is True):
            return None
        amount_mb = indexed_bytes / 1_000_000
        state["training_prompted"] = True
        _save_state(settings, state)
        return (
            f"Diya has indexed {amount_mb:.1f} MB of unique web text for retrieval, "
            "reaching the 250 MB review point. This has not changed the model. "
            "Fine-tuning raw web pages is not enabled; reviewed examples and evaluation "
            "are needed to protect answer quality. Would you like to prepare a reviewed "
            "training dataset? No training will start without your approval."
        )


