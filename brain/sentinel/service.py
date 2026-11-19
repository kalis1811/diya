"""Wire Sentinel into the API's services: settings-driven store and engine."""
from __future__ import annotations

from brain.sentinel.engine import SentinelEngine
from brain.sentinel.monitoring.file_integrity_monitor import FileIntegrityMonitor
from brain.sentinel.response.backends import build_default_backends
from brain.sentinel.store import SentinelStore


def build_sentinel(settings) -> SentinelEngine:
    store = SentinelStore(settings.sentinel_dir,
                          retention_days=settings.sentinel_retention_days)
    protected = tuple(getattr(settings, "sentinel_protected_paths", ()) or ())
    file_monitor = FileIntegrityMonitor(protected) if protected else None
    engine = SentinelEngine(
        store, file_monitor=file_monitor, protected_paths=protected,
        action_backends=build_default_backends(
            firewall_rules=getattr(settings, "sentinel_firewall_rules", False),
            data_dir=settings.sentinel_dir, protected_paths=protected))
    engine.set_enabled(getattr(settings, "sentinel_enabled", False))
    return engine
