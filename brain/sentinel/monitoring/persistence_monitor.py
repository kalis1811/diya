"""Read-only persistence inventory: autoruns, services and scheduled tasks.

Nothing here starts, stops, creates or deletes anything; it only enumerates
Windows persistence locations so later rules can diff them against a baseline.
"""
from __future__ import annotations

import csv
import io
import os
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from brain.sentinel.monitoring import MonitorUnavailable

_REGISTRY_KEYS = (
    (r"HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run"),
    (r"HKCU", r"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
    (r"HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"),
    (r"HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce"),
    (r"HKLM", r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"),
)


def _permission_hint(error: str) -> str:
    text = error.casefold()
    if "accessdenied" in text or "privilege" in text or "denied" in text:
        return " without administrator rights"
    return ""


@dataclass(frozen=True)
class AutorunEntry:
    source: str
    location: str
    name: str
    command: str


@dataclass(frozen=True)
class ServiceInfo:
    name: str
    display_name: str
    binpath: str
    start_type: str
    status: str


@dataclass(frozen=True)
class ScheduledTaskInfo:
    name: str
    command: str
    run_as: str
    schedule: str


def _hive(prefix: str):
    import winreg
    return {"HKCU": winreg.HKEY_CURRENT_USER,
            "HKLM": winreg.HKEY_LOCAL_MACHINE}[prefix]


def _windows_registry_autoruns() -> Iterable[tuple[str, str, str]]:
    try:
        import winreg
    except ImportError as exc:
        raise MonitorUnavailable("Windows registry", "winreg is only available on Windows") from exc
    entries = []
    for prefix, path in _REGISTRY_KEYS:
        location = f"{prefix}\\{path}"
        try:
            with winreg.OpenKey(_hive(prefix), path, 0, winreg.KEY_READ) as key:
                index = 0
                while True:
                    try:
                        name, value, _kind = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    if name and isinstance(value, str):
                        entries.append((location, name, value))
                    index += 1
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise MonitorUnavailable("Windows registry autoruns", str(exc)) from exc
    return entries


def _default_startup_dirs() -> list[Path]:
    dirs = []
    for env in ("APPDATA", "PROGRAMDATA"):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu"
                        / "Programs" / "Startup")
    return dirs


def _psutil_services() -> Iterable[object]:
    """Yield raw psutil service handles; each is resolved individually.

    as_dict() raises AccessDenied for protected services, so resolving lazily
    downstream lets one locked service not hide the rest of the inventory.
    """
    try:
        import psutil
    except ImportError as exc:
        raise MonitorUnavailable("psutil", "package is not installed") from exc
    win_service_iter = getattr(psutil, "win_service_iter", None)
    if win_service_iter is None:
        raise MonitorUnavailable("Windows services", "only available on Windows")
    try:
        return list(win_service_iter())
    except OSError as exc:
        raise MonitorUnavailable("Windows services", str(exc)) from exc


def _run_schtasks() -> str:
    command = ["schtasks", "/query", "/fo", "CSV", "/v"]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, errors="replace", timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MonitorUnavailable("scheduled tasks", str(exc)) from exc
    if result.returncode != 0:
        raise MonitorUnavailable("scheduled tasks", result.stderr.strip()[:200])
    return result.stdout


def parse_schtasks_csv(text: str) -> list[ScheduledTaskInfo]:
    if not text.strip():
        return []
    reader = csv.reader(io.StringIO(text))
    columns: dict[str, int] | None = None
    tasks = []
    for row in reader:
        lowered = [cell.strip().casefold() for cell in row]
        if columns is None:
            if "taskname" in lowered and "task to run" in lowered:
                columns = {name: index for index, name in enumerate(lowered)}
            continue
        name_index = columns.get("taskname")
        if name_index is None or name_index >= len(row) or not row[name_index].strip():
            continue
        tasks.append(ScheduledTaskInfo(
            name=row[name_index].strip(),
            command=row[columns["task to run"]].strip()
            if columns.get("task to run", len(row)) < len(row) else "",
            run_as=row[columns["run as user"]].strip()
            if columns.get("run as user", len(row)) < len(row) else "",
            schedule=row[columns["scheduled task state"]].strip()
            if columns.get("scheduled task state", len(row)) < len(row) else "",
        ))
    return tasks


class PersistenceMonitor:
    def __init__(self, registry_reader: Callable[[], Iterable[tuple[str, str, str]]] | None = None,
                 startup_dirs: Callable[[], Iterable[Path]] | None = None,
                 service_iterator: Callable[[], Iterable[dict]] | None = None,
                 task_runner: Callable[[], str] | None = None):
        self._registry_reader = registry_reader or _windows_registry_autoruns
        self._startup_dirs = startup_dirs or _default_startup_dirs
        self._service_iterator = service_iterator or _psutil_services
        self._task_runner = task_runner or _run_schtasks

    def autoruns(self) -> list[AutorunEntry]:
        entries = []
        try:
            for location, name, command in self._registry_reader():
                entries.append(AutorunEntry("registry", location, name, command))
            for directory in self._startup_dirs():
                if not directory.exists():
                    continue
                for item in sorted(directory.iterdir()):
                    if item.is_file():
                        entries.append(AutorunEntry(
                            "startup_folder", str(directory), item.name, str(item)))
        except MonitorUnavailable:
            raise
        except OSError as exc:
            raise MonitorUnavailable("persistence sources", str(exc)) from exc
        return entries

    def services(self) -> list[ServiceInfo]:
        self.services_detail: str | None = None
        try:
            raw = list(self._service_iterator())
        except MonitorUnavailable:
            raise
        except OSError as exc:
            raise MonitorUnavailable("Windows services", str(exc)) from exc
        rows = []
        failures = 0
        first_error = ""
        for item in raw:
            try:
                data = item if isinstance(item, dict) else item.as_dict()
            except Exception as exc:  # psutil raises AccessDenied, not OSError
                failures += 1
                first_error = first_error or f"{exc.__class__.__name__}: {exc}"
                continue
            rows.append(ServiceInfo(
                name=str(data.get("name") or ""),
                display_name=str(data.get("display_name") or ""),
                binpath=str(data.get("binpath") or ""),
                start_type=str(data.get("start_type") or ""),
                status=str(data.get("status") or ""),
            ))
        if failures and not rows:
            hint = _permission_hint(first_error)
            raise MonitorUnavailable(
                "Windows services",
                f"none of {failures} services readable{hint} ({first_error})")
        if failures:
            self.services_detail = (
                f"{failures} of {len(raw)} services could not be read"
                f"{_permission_hint(first_error)}; their state changes are not "
                f"monitored ({first_error})")
        rows.sort(key=lambda row: row.name.casefold())
        return rows

    def scheduled_tasks(self) -> list[ScheduledTaskInfo]:
        try:
            return parse_schtasks_csv(self._task_runner())
        except MonitorUnavailable:
            raise
        except OSError as exc:
            raise MonitorUnavailable("scheduled tasks", str(exc)) from exc
