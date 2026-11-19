"""Read-only Windows Security event log reader.

The Security log normally requires administrator rights. When it is not
readable this monitor raises MonitorUnavailable with an explicit reason so the
caller can report the limitation instead of pretending logons are monitored.
"""
from __future__ import annotations

import re
import subprocess
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from brain.sentinel.monitoring import MonitorUnavailable

LOGON_IDS = (4624, 4625)
DEFAULT_IDS = (4624, 4625, 1102)
_XML_DECLARATION = re.compile(r"<\?xml[^>]*\?>")


@dataclass(frozen=True)
class SecurityEvent:
    event_id: int
    time: str
    user: str = ""
    domain: str = ""
    logon_type: str = ""
    ip: str = ""
    success: bool | None = None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _clean_time(value: str) -> str:
    text = value.strip()
    if text.endswith("Z"):
        return text[:19] + "+00:00"
    return text


def parse_security_xml(xml: str | bytes) -> list[SecurityEvent]:
    if isinstance(xml, (bytes, bytearray)):
        text = bytes(xml).decode("utf-8", "replace")
    else:
        text = str(xml)
    # wevtutil /f:xml emits one document per event, each with its own XML
    # declaration; wrap the concatenation so it parses as a single document.
    text = _XML_DECLARATION.sub("", text).lstrip("\ufeff").strip()
    if not text:
        return []
    if not text.startswith("<Events"):
        text = f"<Events>{text}</Events>"
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        raise ValueError(f"Unreadable Security event log XML: {exc}") from exc
    events = []
    for node in root.iter():
        if _local(node.tag) != "Event":
            continue
        event_id = 0
        stamp = ""
        fields: dict[str, str] = {}
        for child in node.iter():
            name = _local(child.tag)
            if name == "EventID" and child.text:
                event_id = int(child.text.strip())
            elif name == "TimeCreated":
                stamp = child.attrib.get("SystemTime", "")
            elif name == "Data":
                fields[child.attrib.get("Name", "")] = (child.text or "").strip()
        if not event_id:
            continue
        if event_id in LOGON_IDS:
            user = fields.get("TargetUserName", "")
            domain = fields.get("TargetDomainName", "")
            logon_type = fields.get("LogonType", "")
            ip = fields.get("IpAddress", "")
            success: bool | None = event_id == 4624
        else:
            user = fields.get("SubjectUserName", "")
            domain = fields.get("SubjectDomainName", "")
            logon_type = ""
            ip = ""
            success = None
        events.append(SecurityEvent(
            event_id=event_id, time=_clean_time(stamp), user=user, domain=domain,
            logon_type=logon_type, ip="" if ip in {"", "-"} else ip, success=success))
    return events


def _wevtutil_runner(ids: tuple[int, ...], max_events: int) -> str:
    filters = " or ".join(f"EventID={event_id}" for event_id in ids)
    xpath = f"*[System[({filters})]]"
    command = ["wevtutil", "qe", "Security", f"/q:{xpath}", "/rd:true",
               f"/c:{max_events}", "/f:xml"]
    try:
        result = subprocess.run(
            command, capture_output=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MonitorUnavailable("Windows Security event log", str(exc)) from exc
    stderr = result.stderr.decode("utf-8", "replace").strip()
    if result.returncode != 0:
        raise PermissionError(stderr or f"wevtutil exited with {result.returncode}")
    payload = result.stdout
    if payload.startswith(b"\xff\xfe") or payload.startswith(b"\xfe\xff"):
        return payload.decode("utf-16", "replace")
    return payload.decode("utf-8", "replace")


class LoginMonitor:
    def __init__(self, runner: Callable[[tuple[int, ...]], str | bytes] | None = None,
                 max_events: int = 100):
        self.max_events = max_events
        self._runner = runner or (lambda ids: _wevtutil_runner(ids, self.max_events))

    def recent(self, ids: Iterable[int] = DEFAULT_IDS) -> list[SecurityEvent]:
        wanted = tuple(int(item) for item in ids)
        try:
            payload = self._runner(wanted)
        except PermissionError as exc:
            raise MonitorUnavailable(
                "Windows Security event log",
                "reading logon events requires administrator rights; run Diya "
                "as administrator to monitor logons") from exc
        except OSError as exc:
            raise MonitorUnavailable("Windows Security event log", str(exc)) from exc
        return [event for event in parse_security_xml(payload) if event.event_id in wanted]
