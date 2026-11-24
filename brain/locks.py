"""Reader/writer lock guarding the knowledge engine.

Queries take the read side so they can overlap. Index refreshes take the
write side; they wait for in-flight queries and block new ones so the engine
is never closed while a query is using it. Writers are preferred so a
refresh cannot be starved by a steady stream of queries.
"""

from __future__ import annotations

import contextlib
import threading


class ReadWriteLock:
    def __init__(self) -> None:
        self._condition = threading.Condition(threading.Lock())
        self._readers = 0
        self._read_depths: dict[int, int] = {}
        self._writer = False
        self._writer_thread: int | None = None
        self._write_depth = 0
        self._writers_waiting = 0

    @contextlib.contextmanager
    def read(self):
        # The owning thread is captured here: a generator or SSE stream can be
        # finalized by a different thread, and the reader count must still drop.
        ident = self.acquire_read()
        try:
            yield
        finally:
            self.release_read(ident)

    def acquire_read(self) -> int:
        ident = threading.get_ident()
        with self._condition:
            depth = self._read_depths.get(ident, 0)
            if depth:
                self._read_depths[ident] = depth + 1
                self._readers += 1
                return ident
            while self._writer or self._writers_waiting:
                self._condition.wait()
            self._read_depths[ident] = 1
            self._readers += 1
            return ident

    def release_read(self, ident: int | None = None) -> None:
        if ident is None:
            ident = threading.get_ident()
        with self._condition:
            depth = self._read_depths.get(ident, 0)
            if depth <= 0:
                raise RuntimeError("release_read() without a matching acquire_read()")
            self._readers -= 1
            if depth == 1:
                del self._read_depths[ident]
                self._condition.notify_all()
            else:
                self._read_depths[ident] = depth - 1

    def acquire_write(self) -> None:
        ident = threading.get_ident()
        with self._condition:
            if self._writer_thread == ident:
                self._write_depth += 1
                return
            if self._read_depths.get(ident):
                raise RuntimeError(
                    "cannot upgrade a read lock to a write lock on the same thread")
            self._writers_waiting += 1
            try:
                while self._writer or self._readers:
                    self._condition.wait()
            finally:
                self._writers_waiting -= 1
            self._writer = True
            self._writer_thread = ident
            self._write_depth = 1

    def release_write(self) -> None:
        ident = threading.get_ident()
        with self._condition:
            if self._writer_thread != ident:
                raise RuntimeError("release_write() without a matching acquire_write()")
            self._write_depth -= 1
            if self._write_depth == 0:
                self._writer = False
                self._writer_thread = None
                self._condition.notify_all()

    def __enter__(self) -> "ReadWriteLock":
        self.acquire_write()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.release_write()
        return False
