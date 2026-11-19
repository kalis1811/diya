import hashlib
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import brain.sentinel.response.backends as backends_module
from brain.sentinel.engine import SentinelEngine
from brain.sentinel.models import Finding, Severity
from brain.sentinel.monitoring.process_monitor import ProcessInfo
from brain.sentinel.response.actions import (
    ActionManager,
    ActionNotAllowed,
    propose_for,
)
from brain.sentinel.response.backends import (
    ActionUnavailable,
    block_remote_ip,
    quarantine_file,
    restore_quarantined_file,
    terminate_process,
)
from brain.sentinel.store import SentinelStore

NOW = datetime(2026, 11, 19, 9, 0, tzinfo=timezone.utc)


class FakeProcessMonitor:
    def __init__(self, rows=None):
        self.rows = rows or []

    def snapshot(self):
        return list(self.rows)


class FakeNetworkMonitor:
    def snapshot(self):
        return []


class FakePersistenceMonitor:
    def autoruns(self):
        return []

    def services(self):
        return []

    def scheduled_tasks(self):
        return []


class FakeLoginMonitor:
    def recent(self):
        return []


def _finding(rule_id="process.office_child_shell", severity=Severity.HIGH,
             confidence=0.75, subject="powershell.exe<-WINWORD.EXE",
             evidence=None, verified=False):
    return Finding(rule_id=rule_id, category="process", severity=severity,
                   confidence=confidence, title="Suspicious activity",
                   subject=subject,
                   evidence=evidence or {"pid": 201,
                                         "exe": r"C:\Windows\System32\powershell.exe"},
                   recommendation="Review.", verified=verified)


def _proc(pid, ppid, name, exe):
    return ProcessInfo(pid=pid, ppid=ppid, name=name, exe=exe,
                       cmdline=exe, username=r"KAMAL\kamal")


def _engine(store, process, backends=None, protected_paths=()):
    return SentinelEngine(
        store, process_monitor=process,
        network_monitor=FakeNetworkMonitor(),
        persistence_monitor=FakePersistenceMonitor(),
        login_monitor=FakeLoginMonitor(),
        action_backends=backends,
        protected_paths=protected_paths,
        clock=lambda: NOW)


def _calls():
    calls = []
    backends = {
        "terminate_process": lambda target: calls.append(("terminate", target)) or {"ok": True},
        "quarantine_file": lambda target: calls.append(("quarantine", target)) or {"ok": True},
        "preserve_evidence": lambda target: calls.append(("evidence", target)) or {"ok": True},
        "block_remote_ip": lambda target: calls.append(("block", target)) or {"ok": True},
        "restore_file": lambda target: calls.append(("restore", target)) or {"ok": True},
    }
    return calls, backends


def test_proposals_are_gated_by_protection_level(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor([_proc(10, 4, "explorer.exe", r"C:\Windows\explorer.exe")])
    engine = _engine(store, process)
    engine.scan_once(now=NOW)

    process.rows.extend([
        _proc(200, 4, "WINWORD.EXE", r"C:\Program Files\Office\WINWORD.EXE"),
        _proc(201, 200, "powershell.exe", r"C:\Windows\System32\powershell.exe"),
    ])
    guardian = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert guardian["actions"] == []
    assert store.actions() == []

    engine.set_protection_level("active_defense")
    later = NOW + timedelta(hours=1)
    process.rows.append(_proc(202, 4, "WINWORD.EXE", r"C:\Program Files\Office\WINWORD.EXE"))
    process.rows.append(_proc(203, 202, "pwsh.exe", r"C:\Program Files\PowerShell\pwsh.exe"))
    result = engine.scan_once(now=later)
    assert [action["kind"] for action in result["actions"]] == ["terminate_process"]
    assert store.actions()[0]["status"] == "proposed"


def test_allowlisted_process_is_never_proposed(tmp_path):
    store = SentinelStore(tmp_path)
    store.add_allowlist("process_path", r"C:\Windows\System32\powershell.exe")
    calls, backends = _calls()
    engine = _engine(store, FakeProcessMonitor(), backends=backends)
    engine.set_protection_level("active_defense")
    finding = _finding()
    assert propose_for(finding, store.is_allowed) == []
    proposed = engine.actions.propose([finding])
    assert proposed == []
    assert calls == []


def test_execution_requires_approval_then_calls_backend_once(tmp_path):
    calls, backends = _calls()
    manager = ActionManager(SentinelStore(tmp_path), backends=backends)
    actions = manager.propose([_finding()])
    assert len(actions) == 1
    action_id = actions[0]["id"]
    with pytest.raises(ActionNotAllowed):
        manager.execute(action_id)
    assert manager.approve(action_id)["status"] == "approved"
    executed = manager.execute(action_id)
    assert executed["status"] == "executed"
    assert calls == [("terminate", "201")]
    with pytest.raises(ActionNotAllowed):
        manager.execute(action_id)


def test_emergency_stop_blocks_execution_until_released(tmp_path):
    calls, backends = _calls()
    store = SentinelStore(tmp_path)
    engine = _engine(store, FakeProcessMonitor(), backends=backends)
    actions = engine.actions.propose([_finding()])
    action_id = actions[0]["id"]
    engine.actions.approve(action_id)
    engine.engage_emergency_stop()
    with pytest.raises(ActionNotAllowed, match="emergency stop"):
        engine.actions.execute(action_id)
    engine.release_emergency_stop()
    assert engine.actions.execute(action_id)["status"] == "executed"
    assert calls == [("terminate", "201")]


def test_persisted_emergency_stop_blocks_execute_after_restart(tmp_path):
    calls, backends = _calls()
    engine = _engine(SentinelStore(tmp_path), FakeProcessMonitor(), backends=backends)
    action_id = engine.actions.propose([_finding()])[0]["id"]
    engine.actions.approve(action_id)
    engine.engage_emergency_stop()

    restarted = _engine(SentinelStore(tmp_path), FakeProcessMonitor(), backends=backends)
    assert restarted.automation_active is False
    with pytest.raises(ActionNotAllowed, match="emergency stop"):
        restarted.actions.execute(action_id)
    assert calls == []

    restarted.release_emergency_stop()
    restarted.actions.execute(action_id)
    assert calls == [("terminate", "201")]


def test_denied_actions_never_execute(tmp_path):
    calls, backends = _calls()
    manager = ActionManager(SentinelStore(tmp_path), backends=backends)
    action_id = manager.propose([_finding()])[0]["id"]
    assert manager.deny(action_id)["status"] == "denied"
    with pytest.raises(ActionNotAllowed):
        manager.execute(action_id)
    assert calls == []


def test_missing_backend_fails_loudly(tmp_path):
    manager = ActionManager(SentinelStore(tmp_path))
    action_id = manager.propose([_finding()])[0]["id"]
    manager.approve(action_id)
    with pytest.raises(ActionUnavailable, match="administrator|not configured"):
        manager.execute(action_id)


def test_terminate_refuses_protected_pids():
    with pytest.raises(ActionUnavailable, match="protected"):
        terminate_process("4")


def test_quarantine_and_restore_roundtrip(tmp_path):
    original = tmp_path / "evil.lnk"
    original.write_text("payload", encoding="utf-8")
    result = quarantine_file(original, tmp_path / "quarantine")
    assert not original.exists()
    quarantined = Path(result["quarantine_path"])
    assert quarantined.exists()
    assert result["sha256"]
    restored = restore_quarantined_file(
        result["quarantine_path"], quarantine_dir=tmp_path / "quarantine")
    assert Path(restored["restored_to"]) == original
    assert original.read_text(encoding="utf-8") == "payload"


def test_quarantine_keeps_original_when_copy_fails(tmp_path, monkeypatch):
    original = tmp_path / "evil.exe"
    original.write_text("payload", encoding="utf-8")

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(backends_module.shutil, "copy2", boom)
    with pytest.raises(ActionUnavailable, match="original left in place"):
        quarantine_file(original, tmp_path / "quarantine")
    assert original.read_text(encoding="utf-8") == "payload"
    leftovers = [p.name for p in (tmp_path / "quarantine").iterdir()
                 if not p.name.endswith(".json")]
    assert leftovers == []


def test_quarantine_keeps_original_when_copy_is_corrupt(tmp_path, monkeypatch):
    original = tmp_path / "evil.exe"
    original.write_text("payload", encoding="utf-8")

    def corrupt(src, dst):
        Path(dst).write_text("tampered", encoding="utf-8")

    monkeypatch.setattr(backends_module.shutil, "copy2", corrupt)
    with pytest.raises(ActionUnavailable, match="original left in place"):
        quarantine_file(original, tmp_path / "quarantine")
    assert original.read_text(encoding="utf-8") == "payload"
    leftovers = [p.name for p in (tmp_path / "quarantine").iterdir()
                 if not p.name.endswith(".json")]
    assert leftovers == []


def test_restore_refuses_paths_outside_quarantine_dir(tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    source = outside / "file.bin"
    source.write_text("payload", encoding="utf-8")
    (outside / "file.bin.json").write_text(json.dumps({
        "original": str(tmp_path / "file.bin"),
        "sha256": hashlib.sha256(b"payload").hexdigest(),
    }), encoding="utf-8")
    quarantine_dir = tmp_path / "quarantine"
    quarantine_dir.mkdir()
    with pytest.raises(ActionUnavailable, match="quarantine"):
        restore_quarantined_file(str(source), quarantine_dir=quarantine_dir)
    assert source.exists()


def test_restore_refuses_protected_original_target(tmp_path):
    original = tmp_path / "evil.lnk"
    original.write_text("payload", encoding="utf-8")
    result = quarantine_file(original, tmp_path / "quarantine")
    manifest = Path(result["manifest_path"])
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["original"] = r"C:\Windows\System32\evil.lnk"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ActionUnavailable, match="protected"):
        restore_quarantined_file(
            result["quarantine_path"], quarantine_dir=tmp_path / "quarantine")


def test_quarantine_refuses_system_directories(tmp_path):
    with pytest.raises(ActionUnavailable, match="protected"):
        quarantine_file(Path(r"C:\Windows\System32\drivers\etc\hosts"),
                        tmp_path / "quarantine")


def test_block_remote_ip_requires_explicit_enablement():
    with pytest.raises(ActionUnavailable, match="admin"):
        block_remote_ip("93.184.216.34", enabled=False)


def test_block_remote_ip_rejects_loopback_and_invalid():
    with pytest.raises(ValueError):
        block_remote_ip("127.0.0.1", enabled=True)
    with pytest.raises(ValueError):
        block_remote_ip("not-an-ip", enabled=True)


def test_incident_response_level_preserves_evidence_bundle(tmp_path):
    store = SentinelStore(tmp_path)
    process = FakeProcessMonitor([_proc(10, 4, "explorer.exe", r"C:\Windows\explorer.exe")])
    engine = _engine(store, process)
    engine.scan_once(now=NOW)
    engine.set_protection_level("incident_response")
    process.rows.extend([
        _proc(200, 4, "WINWORD.EXE", r"C:\Program Files\Office\WINWORD.EXE"),
        _proc(201, 200, "powershell.exe", r"C:\Windows\System32\powershell.exe"),
    ])
    result = engine.scan_once(now=NOW + timedelta(seconds=15))
    assert result["incidents"]
    bundles = list((tmp_path / "evidence").glob("incident-*.json"))
    assert len(bundles) == 1
    assert result["incidents"][0]["id"] in bundles[0].read_text(encoding="utf-8")


def test_action_store_survives_restart_and_is_listed(tmp_path):
    store = SentinelStore(tmp_path)
    manager = ActionManager(store, backends={})
    action_id = manager.propose([_finding()])[0]["id"]
    manager.approve(action_id)
    reopened = SentinelStore(tmp_path)
    rows = reopened.actions()
    assert rows[0]["id"] == action_id
    assert rows[0]["status"] == "approved"


def test_action_store_rejects_corrupt_file(tmp_path):
    store = SentinelStore(tmp_path)
    tmp_path.mkdir(exist_ok=True)
    store.action_path.write_text("{broken", encoding="utf-8")
    with pytest.raises(RuntimeError, match="actions"):
        store.actions()
