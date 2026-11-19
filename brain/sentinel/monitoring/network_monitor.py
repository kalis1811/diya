"""Read-only network connection inventory built from psutil snapshots."""
from __future__ import annotations

import ipaddress
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from brain.sentinel.monitoring import MonitorUnavailable


@dataclass(frozen=True)
class ConnectionInfo:
    local_address: str
    local_port: int
    remote_address: str
    remote_port: int
    status: str
    pid: int | None
    process: str


def _addr(value) -> tuple[str, int]:
    if not value or not isinstance(value, (tuple, list)) or len(value) < 2:
        return "", 0
    host = str(value[0] or "")
    try:
        port = int(value[1] or 0)
    except (TypeError, ValueError):
        port = 0
    return host, port


def _field(row, name: str):
    if isinstance(row, dict):
        return row.get(name)
    return getattr(row, name, None)


def _psutil_connections() -> Iterable:
    try:
        import psutil
    except ImportError as exc:
        raise MonitorUnavailable("psutil", "package is not installed") from exc
    try:
        return psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, OSError) as exc:
        raise MonitorUnavailable("network connections", str(exc)) from exc


def _psutil_process_name(pid: int) -> str:
    import psutil
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return ""


def is_public_address(host: str) -> bool:
    try:
        address = ipaddress.ip_address(str(host).strip())
    except ValueError:
        return False
    return address.is_global


class NetworkMonitor:
    def __init__(self, connections: Callable[[], Iterable] | None = None,
                 process_name: Callable[[int], str] | None = None):
        self._connections = connections or _psutil_connections
        self._process_name = process_name or _psutil_process_name

    def snapshot(self) -> list[ConnectionInfo]:
        try:
            raw = list(self._connections())
        except MonitorUnavailable:
            raise
        except OSError as exc:
            raise MonitorUnavailable("network connections", str(exc)) from exc
        rows = []
        for item in raw:
            local_host, local_port = _addr(_field(item, "laddr"))
            remote_host, remote_port = _addr(_field(item, "raddr"))
            pid = _field(item, "pid")
            pid = pid if isinstance(pid, int) else None
            rows.append(ConnectionInfo(
                local_address=local_host, local_port=local_port,
                remote_address=remote_host, remote_port=remote_port,
                status=str(_field(item, "status") or ""),
                pid=pid,
                process=self._process_name(pid) if pid is not None else "",
            ))
        return rows

    @staticmethod
    def listeners(rows: list[ConnectionInfo]) -> list[ConnectionInfo]:
        return [row for row in rows if row.status == "LISTEN"]

    @staticmethod
    def outbound(rows: list[ConnectionInfo]) -> list[ConnectionInfo]:
        return [row for row in rows
                if row.status == "ESTABLISHED" and row.remote_address]
