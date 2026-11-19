"""Read-only monitors over Windows-native data sources.

Every monitor is a thin adapter: it normalizes one OS facility into plain
dataclasses and never writes, blocks, kills, or elevates.
"""
from __future__ import annotations


class MonitorUnavailable(RuntimeError):
    """A Windows data source is missing, blocked, or needs administrator rights."""

    def __init__(self, source: str, detail: str = ""):
        self.source = source
        self.detail = detail
        super().__init__(f"{source} unavailable: {detail}" if detail else f"{source} unavailable")
