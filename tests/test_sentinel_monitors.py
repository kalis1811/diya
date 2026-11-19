import csv
import io
from pathlib import Path

import pytest

from brain.sentinel.monitoring import MonitorUnavailable
from brain.sentinel.monitoring.file_integrity_monitor import (
    FileIntegrityMonitor,
    diff_snapshots,
)
from brain.sentinel.monitoring.login_monitor import (
    LoginMonitor,
    parse_security_xml,
)
from brain.sentinel.monitoring.network_monitor import (
    ConnectionInfo,
    NetworkMonitor,
    is_public_address,
)
from brain.sentinel.monitoring.persistence_monitor import (
    PersistenceMonitor,
    parse_schtasks_csv,
)
from brain.sentinel.monitoring.process_monitor import (
    ProcessMonitor,
    new_processes,
)


class FakeProcess:
    def __init__(self, **info):
        self.info = info


def test_process_snapshot_normalizes_psutil_rows():
    rows = [
        FakeProcess(pid=100, ppid=4, name="explorer.exe",
                    exe=r"C:\Windows\explorer.exe",
                    cmdline=[r"C:\Windows\explorer.exe"], username="KAMAL\\kamal"),
        {"pid": 200, "ppid": 100, "name": "pwsh.exe", "exe": r"C:\Program Files\PowerShell\7\pwsh.exe",
         "cmdline": ["pwsh.exe", "-NoProfile"], "username": "KAMAL\\kamal"},
    ]
    snapshot = ProcessMonitor(iterator=lambda: rows).snapshot()
    assert [row.pid for row in snapshot] == [100, 200]
    assert snapshot[1].cmdline == r"pwsh.exe -NoProfile"
    assert snapshot[1].ppid == 100


def test_process_snapshot_tolerates_missing_access_fields():
    rows = [{"pid": 5, "ppid": 0, "name": "System", "exe": None,
             "cmdline": None, "username": None}]
    snapshot = ProcessMonitor(iterator=lambda: rows).snapshot()
    assert snapshot[0].exe == ""
    assert snapshot[0].username == ""


def test_new_processes_reports_only_unseen_pids():
    previous = ProcessMonitor(iterator=lambda: [
        {"pid": 1, "name": "a.exe"}, {"pid": 2, "name": "b.exe"}]).snapshot()
    current = ProcessMonitor(iterator=lambda: [
        {"pid": 2, "name": "b.exe"}, {"pid": 3, "name": "c.exe"}]).snapshot()
    assert [row.pid for row in new_processes(current, previous)] == [3]


def test_network_snapshot_normalizes_address_tuples_and_resolves_names():
    raw = [
        {"laddr": ("127.0.0.1", 8400), "raddr": "", "status": "LISTEN", "pid": 10,
         "type": 1},
        {"laddr": ("192.168.1.20", 51244), "raddr": ("93.184.216.34", 443),
         "status": "ESTABLISHED", "pid": 11, "type": 1},
        {"laddr": ("0.0.0.0", 0), "raddr": ("8.8.8.8", 53), "status": "NONE",
         "pid": None, "type": 2},
    ]
    monitor = NetworkMonitor(connections=lambda: raw,
                             process_name=lambda pid: {10: "python.exe",
                                                       11: "chrome.exe"}.get(pid, ""))
    rows = monitor.snapshot()
    assert rows[1].remote_address == "93.184.216.34"
    assert rows[1].process == "chrome.exe"
    assert [row.local_port for row in monitor.listeners(rows)] == [8400]
    outbound = monitor.outbound(rows)
    assert [row.pid for row in outbound] == [11]


def test_public_address_filter_excludes_local_ranges():
    assert is_public_address("93.184.216.34")
    assert not is_public_address("192.168.1.20")
    assert not is_public_address("10.0.0.5")
    assert not is_public_address("127.0.0.1")
    assert not is_public_address("169.254.10.1")
    assert not is_public_address("")
    assert not is_public_address("fe80::1")


def test_parse_schtasks_csv_handles_quoted_commas():
    output = (
        '"HostName","TaskName","Next Run Time","Status","Logon Mode","Last Run Time",'
        '"Last Result","Author","Task To Run","Start In","Comment","Scheduled Task State",'
        '"Idle Time","Power Management","Run As User","Delete If Not Run","Idle","Logon",'
        '"Scheduled","Run Only If Idle","Hidden","Run Only If Network Available"'
        "\n"
        '"KAMAL","\\DiyaHealth","11/20/2026 9:00:00 AM","Ready","Interactive/Background",'
        '"11/19/2026 9:00:00 AM","0","KAMAL\\kamal","C:\\Tools\\health.cmd, --check",'
        '"C:\\Tools","checks health","Enabled","Disabled","Stop On Battery Mode",'
        '"KAMAL\\kamal","Disabled","Disabled","Enabled","Disabled","Enabled","Disabled",'
        '"Enabled"\n'
    )
    tasks = parse_schtasks_csv(output)
    assert len(tasks) == 1
    assert tasks[0].name == "\\DiyaHealth"
    assert tasks[0].command == r"C:\Tools\health.cmd, --check"
    assert tasks[0].run_as == r"KAMAL\kamal"
    assert tasks[0].schedule == "Enabled"


def test_parse_schtasks_csv_skips_headers_and_noise():
    assert parse_schtasks_csv("") == []
    assert parse_schtasks_csv('"HostName","TaskName"\n') == []
    assert parse_schtasks_csv('INFO: There are no scheduled tasks.\n') == []


def test_persistence_monitor_combines_registry_and_startup_folders(tmp_path):
    startup = tmp_path / "Startup"
    startup.mkdir()
    (startup / "good.lnk").write_bytes(b"shortcut")

    def registry_reader():
        return [("HKCU\\...\\Run", "OneDrive", r"C:\OneDrive.exe /background")]

    monitor = PersistenceMonitor(registry_reader=registry_reader,
                                 startup_dirs=lambda: [startup],
                                 service_iterator=lambda: [])
    rows = monitor.autoruns()
    assert {(row.name, row.source) for row in rows} == {
        ("OneDrive", "registry"), ("good.lnk", "startup_folder")}
    assert monitor.services() == []


def test_persistence_monitor_normalizes_services():
    raw = [{"name": "Spooler", "display_name": "Print Spooler",
            "binpath": r"C:\Windows\System32\spoolsv.exe", "start_type": "automatic",
            "status": "running"}]
    monitor = PersistenceMonitor(service_iterator=lambda: raw)
    rows = monitor.services()
    assert rows[0].name == "Spooler"
    assert rows[0].start_type == "automatic"


def test_persistence_monitor_reports_missing_sources_loudly():
    def broken():
        raise OSError("registry unavailable")
    with pytest.raises(MonitorUnavailable):
        PersistenceMonitor(registry_reader=broken,
                           startup_dirs=lambda: []).autoruns()


SECURITY_XML = """<Events>
<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">
  <System><EventID>4625</EventID>
    <TimeCreated SystemTime="2026-11-19T09:15:01.1234567Z"/>
  </System>
  <EventData>
    <Data Name="TargetUserName">kamal</Data>
    <Data Name="TargetDomainName">KAMAL</Data>
    <Data Name="LogonType">3</Data>
    <Data Name="IpAddress">185.220.101.4</Data>
    <Data Name="Status">0xc000006d</Data>
  </EventData>
</Event>
<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">
  <System><EventID>4624</EventID>
    <TimeCreated SystemTime="2026-11-19T09:16:00.0000000Z"/>
  </System>
  <EventData>
    <Data Name="TargetUserName">kamal</Data>
    <Data Name="TargetDomainName">KAMAL</Data>
    <Data Name="LogonType">2</Data>
    <Data Name="IpAddress">127.0.0.1</Data>
  </EventData>
</Event>
<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">
  <System><EventID>1102</EventID>
    <TimeCreated SystemTime="2026-11-19T09:30:00.0000000Z"/>
  </System>
  <EventData>
    <Data Name="SubjectUserName">kamal</Data>
  </EventData>
</Event>
</Events>
"""


def test_parse_security_xml_extracts_logon_fields():
    events = parse_security_xml(SECURITY_XML)
    assert [event.event_id for event in events] == [4625, 4624, 1102]
    failed, success, cleared = events
    assert failed.success is False
    assert failed.user == "kamal"
    assert failed.ip == "185.220.101.4"
    assert failed.logon_type == "3"
    assert failed.time.startswith("2026-11-19T09:15:01")
    assert success.success is True
    assert cleared.success is None
    assert cleared.user == "kamal"


def test_login_monitor_raises_when_security_log_is_unreadable():
    def denied(_ids):
        raise PermissionError("Access is denied.")
    with pytest.raises(MonitorUnavailable) as error:
        LoginMonitor(runner=denied).recent()
    assert "administrator" in str(error.value).lower()


def test_login_monitor_returns_parsed_events_from_runner():
    monitor = LoginMonitor(runner=lambda _ids: SECURITY_XML)
    assert [event.event_id for event in monitor.recent()] == [4625, 4624, 1102]


def test_parse_security_xml_accepts_concatenated_wevtutil_documents():
    declaration = '<?xml version="1.0" encoding="utf-8" standalone="yes"?>'
    payload = (
        declaration + "\n"
        '<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">'
        "<System><EventID>4625</EventID>"
        '<TimeCreated SystemTime="2026-11-19T09:15:01.1234567Z"/>'
        "</System></Event>\n"
        + declaration + "\n"
        '<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">'
        "<System><EventID>4624</EventID>"
        '<TimeCreated SystemTime="2026-11-19T09:16:00.0000000Z"/>'
        "</System></Event>\n"
    )
    events = parse_security_xml(payload)
    assert [event.event_id for event in events] == [4625, 4624]
    assert events[0].success is False
    assert events[1].success is True


def test_parse_security_xml_accepts_utf8_bytes_and_empty_payload():
    assert parse_security_xml(b"") == []
    single = (b'<?xml version="1.0" encoding="utf-8"?>'
              b"<Event><System><EventID>1102</EventID></System></Event>")
    assert [event.event_id for event in parse_security_xml(single)] == [1102]


def test_file_integrity_detects_modified_created_and_deleted(tmp_path):
    watched = tmp_path / "watched"
    watched.mkdir()
    changed = watched / "changed.txt"
    removed = watched / "removed.txt"
    changed.write_text("v1", encoding="utf-8")
    removed.write_text("bye", encoding="utf-8")
    monitor = FileIntegrityMonitor(paths=[watched])
    before = monitor.snapshot()
    changed.write_text("v2", encoding="utf-8")
    removed.unlink()
    (watched / "new.txt").write_text("hi", encoding="utf-8")
    after = monitor.snapshot()
    changes = diff_snapshots(before, after)
    by_path = {Path(row.path).name: row.change for row in changes}
    assert by_path == {"changed.txt": "modified", "removed.txt": "deleted",
                       "new.txt": "created"}
    assert all(len(row.before or "") in {0, 64} for row in changes)


def test_file_integrity_snapshot_is_stable_when_nothing_changes(tmp_path):
    target = tmp_path / "file.bin"
    target.write_bytes(b"stable")
    monitor = FileIntegrityMonitor(paths=[target])
    assert monitor.snapshot() == monitor.snapshot()


def test_file_integrity_skips_oversized_files(tmp_path):
    target = tmp_path / "big.bin"
    target.write_bytes(b"x" * 64)
    monitor = FileIntegrityMonitor(paths=[target], max_file_bytes=16)
    assert monitor.snapshot()[str(target)] == "skipped"


class UnqueryableService:
    def as_dict(self):
        raise OSError("service is not querable (not enough privileges)")


def test_persistence_monitor_skips_unqueryable_services_and_reports_it():
    monitor = PersistenceMonitor(service_iterator=lambda: [
        UnqueryableService(),
        {"name": "Spooler", "display_name": "Print Spooler",
         "binpath": r"C:\Windows\System32\spoolsv.exe",
         "start_type": "automatic", "status": "running"}])
    rows = monitor.services()
    assert [row.name for row in rows] == ["Spooler"]
    assert "administrator" in (monitor.services_detail or "").lower()


class VanishedService:
    def as_dict(self):
        raise FileNotFoundError(
            "[WinError 2] (originated from QueryServiceConfig2W)")


def test_persistence_monitor_does_not_blame_privileges_for_missing_service():
    monitor = PersistenceMonitor(service_iterator=lambda: [
        VanishedService(),
        {"name": "Spooler", "display_name": "Print Spooler",
         "binpath": r"C:\Windows\System32\spoolsv.exe",
         "start_type": "automatic", "status": "running"}])
    assert [row.name for row in monitor.services()] == ["Spooler"]
    detail = (monitor.services_detail or "").casefold()
    assert "filenotfounderror" in detail
    assert "administrator" not in detail


def test_persistence_monitor_raises_when_no_service_is_readable():
    monitor = PersistenceMonitor(service_iterator=lambda: [UnqueryableService()])
    with pytest.raises(MonitorUnavailable):
        monitor.services()
