"""Scope validation for authorized testing.

Only loopback targets are allowed by default. Any other host must be added to
the scan_host allowlist first, so Diya never scans arbitrary public targets
because a prompt asked it to.
"""
from __future__ import annotations

import ipaddress
from collections.abc import Callable
from pathlib import Path

Allowlist = Callable[[str, str], bool]

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class ScopeError(ValueError):
    """Raised when a target is outside the explicitly authorized scope."""


def validate_host_target(target: str, allowlist: Allowlist) -> str:
    text = str(target or "").strip()
    if not text:
        raise ScopeError("Assessment target host must not be blank")
    if "://" in text:
        raise ScopeError("Provide a plain host, not a URL with a scheme")
    if text.count(":") == 1 and not text.startswith("["):
        raise ScopeError("Provide a host without a port; scanning a port range "
                         "is done by the tool itself")
    lowered = text.casefold()
    if lowered in _LOOPBACK_HOSTS:
        return lowered
    allowed = allowlist("scan_host", lowered)
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        address = None
    if address is not None:
        if address.is_loopback or address.is_unspecified:
            raise ScopeError("Unspecified or loopback-style addresses outside "
                             "localhost are not allowed; use 127.0.0.1")
        if not allowed:
            raise ScopeError(
                f"{address} is not in the scan_host allowlist; add it with an "
                "explicit reason before scanning it")
        return str(address)
    if not allowed:
        raise ScopeError(
            f"{lowered} is not in the scan_host allowlist; only localhost is "
            "allowed by default")
    return lowered


def validate_path_target(target: str) -> str:
    path = Path(str(target or "").strip())
    if not str(path):
        raise ScopeError("Assessment target path must not be blank")
    if not path.exists():
        raise ScopeError(f"Assessment target path does not exist: {target}")
    return str(path.resolve())
