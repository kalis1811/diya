"""Lifecycle guards for the Sentinel background loop."""
from __future__ import annotations

import base64
import time

from fastapi.testclient import TestClient

from brain.api import create_app
from brain.config import Settings

from conftest import TEST_ADMIN_PASSWORD


class FakeChatEngine:
    def chunk_count(self):
        return 0


class FakeSentinel:
    def __init__(self):
        self._enabled = False
        self.scans = 0
        self.fail = False

    @property
    def enabled(self):
        return self._enabled

    def set_enabled(self, value):
        self._enabled = bool(value)
        return self._enabled

    def scan_once(self):
        self.scans += 1
        if self.fail:
            raise RuntimeError("monitor exploded")
        return {"status": "ok", "sources": {}}


def _client(tmp_path, sentinel, *, enabled):
    settings = Settings(
        raw_dir=tmp_path / "raw", index_path=tmp_path / "index",
        admin_password=TEST_ADMIN_PASSWORD, sentinel_dir=tmp_path / "sentinel",
        sentinel_enabled=enabled, tts_engine="off", stt_engine="off",
        voice_warmup=False)
    # Poll fast so the test observes the loop quickly. Production keeps the
    # 5-second floor; this only replaces the value after validation.
    object.__setattr__(settings, "sentinel_poll_seconds", 0.05)
    client = TestClient(create_app(
        engine=FakeChatEngine(), settings=settings, sentinel=sentinel))
    token = base64.b64encode(
        f"{settings.admin_username}:{TEST_ADMIN_PASSWORD}".encode()).decode()
    client.headers["Authorization"] = f"Basic {token}"
    return client


def _wait_for(predicate, message, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError(message)


def test_background_loop_pauses_resumes_and_stops(tmp_path):
    sentinel = FakeSentinel()
    client = _client(tmp_path, sentinel, enabled=True)

    with client:
        _wait_for(lambda: sentinel.scans >= 2,
                  "the loop did not start scanning")

        sentinel.set_enabled(False)
        time.sleep(0.15)  # let any in-flight scan finish
        paused = sentinel.scans
        time.sleep(0.3)
        assert sentinel.scans == paused, "paused monitoring kept scanning"

        sentinel.set_enabled(True)
        _wait_for(lambda: sentinel.scans > paused,
                  "monitoring did not resume after re-enabling")

        sentinel.fail = True
        _wait_for(
            lambda: any(entry["category"] == "sentinel_scan_failed"
                        for entry in client.get(
                            "/admin/software-log?limit=50").json()["entries"]),
            "a failed scan was not logged")
        sentinel.fail = False

        resumed = sentinel.scans
        _wait_for(lambda: sentinel.scans > resumed,
                  "the loop died after a scan failure")

    time.sleep(0.3)
    stopped = sentinel.scans
    time.sleep(0.2)
    assert sentinel.scans == stopped, "the loop kept scanning after shutdown"


def test_background_loop_stays_off_when_disabled(tmp_path):
    sentinel = FakeSentinel()
    client = _client(tmp_path, sentinel, enabled=False)

    with client:
        time.sleep(0.3)
        assert sentinel.scans == 0
        assert sentinel.enabled is False
