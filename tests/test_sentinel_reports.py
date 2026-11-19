from datetime import datetime, timezone

import pytest

from brain.sentinel.reports import build_daily_report, report_markdown
from brain.sentinel.store import SentinelStore

NOW = datetime(2026, 11, 19, 18, 0, tzinfo=timezone.utc)


def _event(rule_id, severity, created_at, category="process", **extra):
    row = {"rule_id": rule_id, "severity": severity, "category": category,
           "title": f"{rule_id} title", "subject": "subject", "confidence": 0.6,
           "verified": False, "created_at": created_at, "status": "new",
           "evidence": {}, "recommendation": "review"}
    row.update(extra)
    return row


def test_report_counts_only_the_requested_day(tmp_path):
    store = SentinelStore(tmp_path)
    store.append_event(_event("a.one", "HIGH", "2026-11-19T01:00:00+00:00"))
    store.append_event(_event("a.two", "MEDIUM", "2026-11-19T10:00:00+00:00",
                              category="network"))
    store.append_event(_event("a.three", "CRITICAL", "2026-11-18T10:00:00+00:00"))
    report = build_daily_report(store, now=NOW)
    assert report["day"] == "2026-11-19"
    assert report["total_findings"] == 2
    assert report["events_by_severity"] == {"HIGH": 1, "MEDIUM": 1}
    assert report["events_by_category"] == {"process": 1, "network": 1}


def test_report_includes_open_incidents_and_top_findings(tmp_path):
    store = SentinelStore(tmp_path)
    for index in range(12):
        store.append_event(_event(f"r.{index}", "LOW", f"2026-11-19T0{index % 9}:00:00+00:00"))
    store.save_incident({
        "id": "i1", "title": "HIGH process incident", "severity": "HIGH",
        "summary": "office spawned powershell", "category": "process",
        "finding_ids": ["f1"], "timeline": [], "status": "open",
        "created_at": "2026-11-19T02:00:00+00:00",
        "updated_at": "2026-11-19T02:00:00+00:00"})
    report = build_daily_report(store, now=NOW)
    assert report["open_incidents"] == 1
    assert len(report["top_findings"]) == 10
    assert report["incidents"][0]["id"] == "i1"


def test_report_rejects_bad_day(tmp_path):
    store = SentinelStore(tmp_path)
    with pytest.raises(ValueError, match="day"):
        build_daily_report(store, day="19-11-2026")


def test_markdown_contains_day_severities_and_incidents(tmp_path):
    store = SentinelStore(tmp_path)
    store.append_event(_event("a.one", "HIGH", "2026-11-19T01:00:00+00:00"))
    store.save_incident({
        "id": "i1", "title": "HIGH process incident", "severity": "HIGH",
        "summary": "office spawned powershell", "category": "process",
        "finding_ids": ["f1"], "timeline": [], "status": "open",
        "created_at": "2026-11-19T02:00:00+00:00",
        "updated_at": "2026-11-19T02:00:00+00:00"})
    report = build_daily_report(store, now=NOW)
    text = report_markdown(report)
    assert "2026-11-19" in text
    assert "HIGH" in text
    assert "HIGH process incident" in text
