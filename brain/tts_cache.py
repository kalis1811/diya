"""Bounded on-disk cache for synthesized speech."""
from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path


class CachedSpeech:
    def __init__(self, engine, directory: Path, *, max_entries: int,
                 signature: str = ""):
        self._engine = engine
        self._directory = Path(directory)
        self._max_entries = max(0, max_entries)
        self._signature = signature
        self.hits = 0
        self.misses = 0

    def __getattr__(self, name):
        return getattr(self._engine, name)

    def synthesize(self, text: str, language: str | None = None) -> bytes:
        if self._max_entries == 0 or not text.strip():
            return self._engine.synthesize(text, language)
        key = hashlib.sha256(
            f"{self._signature}|{language or ''}|{text}".encode("utf-8")
        ).hexdigest()
        path = self._directory / f"{key}.wav"
        try:
            if path.is_file():
                self.hits += 1
                return path.read_bytes()
        except OSError:
            pass
        audio = self._engine.synthesize(text, language)
        if getattr(self._engine, "served_fallback", False):
            return audio
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
            with os.fdopen(fd, "wb") as handle:
                handle.write(audio)
            os.replace(temp_name, path)
            self._trim()
            self.misses += 1
        except OSError:
            pass
        return audio

    def _trim(self) -> None:
        try:
            entries = sorted(self._directory.glob("*.wav"),
                             key=lambda item: item.stat().st_mtime)
        except OSError:
            return
        for old in entries[:max(0, len(entries) - self._max_entries)]:
            try:
                old.unlink()
            except OSError:
                pass
