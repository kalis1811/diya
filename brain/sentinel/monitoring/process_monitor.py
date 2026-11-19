"""Read-only process inventory built from psutil snapshots."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from brain.sentinel.monitoring import MonitorUnavailable

_ATTRIBUTES = ("pid", "ppid", "name", "exe", "cmdline", "username")


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    ppid: int
    name: str
    exe: str
    cmdline: str
    username: str


def _field(row, name: str):
    if isinstance(row, dict):
        return row.get(name)
    info = getattr(row, "info", None)
    if isinstance(info, dict):
        return info.get(name)
    return getattr(row, name, None)


def _cmdline(value) -> str:
    if isinstance(value, (list, tuple)):
        return " ".join(str(part) for part in value if part)
    return str(value or "")


def _psutil_processes() -> Iterable:
    try:
        import psutil
    except ImportError as exc:
        raise MonitorUnavailable("psutil", "package is not installed") from exc
    try:
        yield from psutil.process_iter(_ATTRIBUTES)
    except (psutil.AccessDenied, psutil.NoSuchProcess) as exc:
        raise MonitorUnavailable("process table", str(exc)) from exc


class ProcessMonitor:
    def __init__(self, iterator: Callable[[], Iterable] | None = None):
        self._iterator = iterator or _psutil_processes

    def snapshot(self) -> list[ProcessInfo]:
        try:
            rows = list(self._iterator())
        except MonitorUnavailable:
            raise
        except OSError as exc:
            raise MonitorUnavailable("process table", str(exc)) from exc
        result = []
        for row in rows:
            pid = _field(row, "pid")
            if not isinstance(pid, int):
                continue
            result.append(ProcessInfo(
                pid=pid,
                ppid=int(_field(row, "ppid") or 0),
                name=str(_field(row, "name") or ""),
                exe=str(_field(row, "exe") or ""),
                cmdline=_cmdline(_field(row, "cmdline")),
                username=str(_field(row, "username") or ""),
            ))
        result.sort(key=lambda item: item.pid)
        return result


def new_processes(current: list[ProcessInfo],
                  previous: list[ProcessInfo]) -> list[ProcessInfo]:
    known = {row.pid for row in previous}
    return [row for row in current if row.pid not in known]
