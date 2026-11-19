import json
from datetime import datetime, timedelta, timezone

import pytest

from brain.config import Settings, get_settings
from brain.sentinel.models import Finding, Incident, Severity
from brain.sentinel.store import SentinelStore


def _now() -> datetime:
    return datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)


def _finding(**overrides) -> Finding:
    data = dict(
        rule_id="process.temp_executable",
        category="process",
        severity=Severity.HIGH,
        confidence=0.8,
        title="Executable launched from temp directory",
        subject=r"C:\Users\owner\AppData\Local\Temp\invoice.exe",
        evidence={"pid": 4242, "ppid": 1, "exe": r"C:\Users\owner\AppData\Local\Temp\invoice.exe"},
        recommendation="Inspect the file hash and quarantine it if unsigned.",
    )
    data.update(overrides)
    return Finding(**data)


def test_severity_parses_known_levels_and_rejects_unknown():
    assert Severity.parse("high") is Severity.HIGH
    assert Severity.parse(Severity.CRITICAL) is Severity.CRITICAL
    with pytest.raises(ValueError):
        Severity.parse("SEVERE")


def test_severity_ranks_are_ordered():
    ranks = [severity.rank for severity in (
        Severity.INFO, Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL)]
    assert ranks == sorted(ranks)
    assert len(set(ranks)) == 5


def test_finding_rejects_unknown_category_and_severity():
    with pytest.raises(ValueError):
        _finding(category="kernel")
    with pytest.raises(ValueError):
        _finding(severity="SEVERE")


def test_finding_rejects_confidence_outside_range():
    with pytest.raises(ValueError):
        _finding(confidence=-0.1)
    with pytest.raises(ValueError):
        _finding(confidence=1.1)
    assert _finding(confidence=0.0).confidence == 0.0
    assert _finding(confidence=1.0).confidence == 1.0


def test_finding_requires_identifier_title_and_subject():
    with pytest.raises(ValueError):
        _finding(rule_id="  ")
    with pytest.raises(ValueError):
        _finding(title="")
    with pytest.raises(ValueError):
        _finding(subject=" ")


def test_finding_rejects_unserializable_evidence():
    with pytest.raises(ValueError):
        _finding(evidence={"handle": object()})


def test_finding_defaults_are_unverified_and_open():
    finding = _finding()
    assert finding.verified is False
    assert finding.status == "new"
    assert finding.id


def test_dedupe_key_is_subject_scoped_and_case_insensitive():
    base = _finding()
    same = _finding(subject=base.subject.upper())
    assert base.dedupe_key == same.dedupe_key
    assert base.dedupe_key != _finding(subject=r"C:\Temp\other.exe").dedupe_key
    assert base.dedupe_key != _finding(rule_id="network.beacon").dedupe_key


def test_finding_dict_roundtrip():
    finding = _finding(verified=True, status="investigating")
    restored = Finding.from_dict(finding.to_dict())
    assert restored == finding


def test_incident_timeline_records_entries_and_dict_roundtrip():
    incident = Incident(title="Suspicious login burst", severity=Severity.HIGH,
                        summary="Five failed logons followed by a success.",
                        finding_ids=["f1", "f2"])
    entry = incident.add_timeline("First finding recorded", now=_now())
    assert entry["message"] == "First finding recorded"
    assert entry["timestamp"].startswith("2026-11-19T12:00")
    incident.add_timeline("Session locked", now=_now() + timedelta(minutes=3))
    restored = Incident.from_dict(incident.to_dict())
    assert [row["message"] for row in restored.timeline] == [
        "First finding recorded", "Session locked"]
    assert restored.finding_ids == ["f1", "f2"]


def test_incident_rejects_unknown_status():
    with pytest.raises(ValueError):
        Incident(title="x", severity=Severity.LOW, status="deleted")


def test_store_appends_and_lists_newest_first(tmp_path):
    store = SentinelStore(tmp_path)
    first = _finding(title="first", created_at="2026-11-19T10:00:00+00:00")
    second = _finding(title="second", created_at="2026-11-19T11:00:00+00:00")
    store.append_event(first)
    store.append_event(second)
    rows = store.events()
    assert [row["title"] for row in rows] == ["second", "first"]
    assert rows[0]["dedupe_key"] == second.dedupe_key
    assert rows[0]["verified"] is False
    assert store.events(limit=1)[0]["title"] == "second"


def test_store_filters_by_minimum_severity(tmp_path):
    store = SentinelStore(tmp_path)
    store.append_event(_finding(title="low", severity=Severity.LOW,
                                created_at="2026-11-19T10:00:00+00:00"))
    store.append_event(_finding(title="high", severity=Severity.HIGH,
                                created_at="2026-11-19T11:00:00+00:00"))
    rows = store.events(min_severity=Severity.MEDIUM)
    assert [row["title"] for row in rows] == ["high"]


def test_store_persists_events_across_instances(tmp_path):
    SentinelStore(tmp_path).append_event(_finding(title="kept"))
    rows = SentinelStore(tmp_path).events()
    assert [row["title"] for row in rows] == ["kept"]


def test_duplicate_detection_uses_a_time_window(tmp_path):
    store = SentinelStore(tmp_path)
    finding = _finding(created_at=_now().isoformat())
    store.append_event(finding)
    key = finding.dedupe_key
    assert store.is_duplicate(key, within_seconds=900, now=_now() + timedelta(minutes=10))
    assert not store.is_duplicate(key, within_seconds=900, now=_now() + timedelta(minutes=16))
    assert not store.is_duplicate("other:key", within_seconds=900, now=_now())


def test_retention_prunes_only_old_events(tmp_path):
    store = SentinelStore(tmp_path, retention_days=30)
    store.append_event(_finding(title="old",
                                created_at=(_now() - timedelta(days=40)).isoformat()))
    store.append_event(_finding(title="fresh", created_at=_now().isoformat()))
    assert store.prune(now=_now()) == 1
    assert [row["title"] for row in store.events()] == ["fresh"]
    assert SentinelStore(tmp_path).events()[0]["title"] == "fresh"


def test_event_file_rotation_keeps_newest_records(tmp_path):
    store = SentinelStore(tmp_path, max_bytes=1500)
    for index in range(20):
        store.append_event(_finding(
            title=f"event-{index}",
            created_at=(_now() + timedelta(seconds=index)).isoformat()))
    assert store.event_path.stat().st_size <= 1500
    rows = store.events(limit=500)
    assert rows[0]["title"] == "event-19"
    assert len(rows) < 20


def test_allowlist_persists_and_matches_case_insensitively(tmp_path):
    store = SentinelStore(tmp_path)
    store.add_allowlist("process_path", r"C:\Tools\Safe.exe", reason="owner tool")
    reopened = SentinelStore(tmp_path)
    assert reopened.is_allowed("process_path", r"c:/tools/SAFE.EXE")
    assert not reopened.is_allowed("process_path", r"C:\Tools\Other.exe")
    assert not reopened.is_allowed("remote_ip", r"C:\Tools\Safe.exe")
    assert reopened.allowlist()[0]["reason"] == "owner tool"
    assert reopened.remove_allowlist("process_path", r"c:\tools\safe.exe") is True
    assert not SentinelStore(tmp_path).is_allowed("process_path", r"C:\Tools\Safe.exe")
    assert reopened.remove_allowlist("process_path", r"C:\Tools\Safe.exe") is False


def test_allowlist_rejects_unknown_kinds(tmp_path):
    with pytest.raises(ValueError):
        SentinelStore(tmp_path).add_allowlist("registry_key", "HKLM\\Run")


def test_incidents_save_lookup_and_update(tmp_path):
    store = SentinelStore(tmp_path)
    incident = Incident(title="Temp executable", severity=Severity.HIGH,
                        summary="Unsigned binary executed from temp.")
    incident.add_timeline("Incident opened", now=_now())
    store.save_incident(incident)
    reopened = SentinelStore(tmp_path)
    stored = reopened.get_incident(incident.id)
    assert stored["title"] == "Temp executable"
    assert stored["timeline"][0]["message"] == "Incident opened"

    incident.status = "investigating"
    incident.add_timeline("Owner reviewing evidence", now=_now() + timedelta(minutes=5))
    store.save_incident(incident)
    rows = reopened.incidents()
    assert len(rows) == 1
    assert rows[0]["status"] == "investigating"
    assert len(rows[0]["timeline"]) == 2


def test_sentinel_settings_default_off_with_thirty_day_retention():
    settings = Settings()
    assert settings.sentinel_enabled is False
    assert settings.sentinel_retention_days == 30


@pytest.mark.parametrize("retention", [0, 366])
def test_sentinel_settings_reject_bad_retention(retention):
    with pytest.raises(ValueError):
        Settings(sentinel_retention_days=retention)


@pytest.mark.parametrize("seconds", [1, 7200])
def test_sentinel_settings_reject_bad_poll_interval(seconds):
    with pytest.raises(ValueError):
        Settings(sentinel_poll_seconds=seconds)


def test_sentinel_settings_read_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("BRAIN_SENTINEL_ENABLED", "on")
    monkeypatch.setenv("BRAIN_SENTINEL_RETENTION_DAYS", "7")
    monkeypatch.setenv("BRAIN_SENTINEL_POLL_SECONDS", "30")
    monkeypatch.setenv("BRAIN_SENTINEL_DIR", str(tmp_path / "sentinel"))
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert settings.sentinel_enabled is True
        assert settings.sentinel_retention_days == 7
        assert settings.sentinel_poll_seconds == 30
        assert settings.sentinel_dir == tmp_path / "sentinel"
    finally:
        get_settings.cache_clear()


def test_store_writes_valid_json_lines(tmp_path):
    store = SentinelStore(tmp_path)
    store.append_event(_finding())
    lines = store.event_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["rule_id"] == "process.temp_executable"
