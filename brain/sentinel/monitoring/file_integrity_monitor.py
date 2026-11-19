"""Read-only SHA-256 integrity snapshots for owner-defined protected files.

Only file metadata and hashes are retained; file contents are streamed through
the hasher and never stored or transmitted.
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

_CHUNK = 64 * 1024


@dataclass(frozen=True)
class FileChange:
    path: str
    change: str
    before: str | None
    after: str | None


def _hash_file(path: Path, max_file_bytes: int) -> str:
    try:
        if path.stat().st_size > max_file_bytes:
            return "skipped"
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(_CHUNK), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return "unreadable"


class FileIntegrityMonitor:
    def __init__(self, paths: Iterable[Path], max_file_bytes: int = 32 * 1024 * 1024,
                 max_files: int = 500):
        self.paths = [Path(item) for item in paths]
        self.max_file_bytes = max_file_bytes
        self.max_files = max_files

    def _files(self) -> Iterable[Path]:
        seen = 0
        for root in self.paths:
            if root.is_file():
                yield root
                seen += 1
            elif root.is_dir():
                for item in sorted(root.rglob("*")):
                    if seen >= self.max_files:
                        return
                    if item.is_file():
                        yield item
                        seen += 1
            if seen >= self.max_files:
                return

    def snapshot(self) -> dict[str, str]:
        return {str(path): _hash_file(path, self.max_file_bytes)
                for path in self._files()}


def diff_snapshots(before: dict[str, str], after: dict[str, str]) -> list[FileChange]:
    changes = []
    for path in sorted(set(before) | set(after)):
        old = before.get(path)
        new = after.get(path)
        if old == new:
            continue
        if old is None:
            change = "created"
        elif new is None:
            change = "deleted"
        else:
            change = "modified"
        changes.append(FileChange(path=path, change=change, before=old, after=new))
    return changes
