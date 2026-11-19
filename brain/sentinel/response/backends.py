"""Real executors for approved defensive actions.

Every function here is only reachable after an explicit owner approval through
ActionManager. Refusals are loud: protected processes, protected directories,
and admin-gated firewall changes raise ActionUnavailable with the reason.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

_PROTECTED_PROCESSES = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "svchost.exe", "explorer.exe", "dwm.exe",
    "fontdrvhost.exe",
}
_PROTECTED_ROOTS = (
    "c:\\windows\\",
    "c:\\program files\\",
    "c:\\program files (x86)\\",
    "c:\\programdata\\",
)


class ActionUnavailable(RuntimeError):
    """Raised when an action cannot run or is refused by a safety check."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_protected_location(path: Path, protected_paths: tuple[Path, ...]) -> bool:
    resolved = str(path.resolve()).replace("/", "\\").casefold()
    roots = [str(root) for root in protected_paths]
    roots.extend(root.rstrip("\\") for root in _PROTECTED_ROOTS)
    for root in roots:
        root = root.replace("/", "\\").casefold().rstrip("\\")
        if resolved == root or resolved.startswith(root + "\\"):
            return True
    return False


def terminate_process(target: str) -> dict:
    try:
        pid = int(str(target).strip())
    except ValueError as exc:
        raise ActionUnavailable(f"Process target must be a numeric pid: {target}") from exc
    if pid <= 4:
        raise ActionUnavailable("Refusing to terminate a protected system process")
    try:
        import psutil
    except ImportError as exc:
        raise ActionUnavailable("psutil is not installed") from exc
    try:
        proc = psutil.Process(pid)
        name = proc.name()
    except psutil.NoSuchProcess as exc:
        raise ActionUnavailable(f"Process {pid} no longer exists") from exc
    except psutil.AccessDenied as exc:
        raise ActionUnavailable(
            f"Access denied for process {pid}; run Diya as administrator for "
            "this action") from exc
    if name.casefold() in _PROTECTED_PROCESSES:
        raise ActionUnavailable(f"Refusing to terminate protected process {name}")
    proc.terminate()
    return {"pid": pid, "name": name, "terminated": True}


def quarantine_file(target: str, quarantine_dir: Path,
                    protected_paths: tuple[Path, ...] = ()) -> dict:
    path = Path(target)
    if _is_protected_location(path, protected_paths):
        raise ActionUnavailable(f"Refusing to quarantine protected location: {target}")
    if not path.is_file():
        raise ActionUnavailable(f"File not found: {target}")
    digest = _sha256(path)
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    destination = quarantine_dir / f"{digest[:16]}-{path.name}"
    counter = 1
    while destination.exists():
        counter += 1
        destination = quarantine_dir / f"{digest[:16]}-{counter}-{path.name}"
    original = str(path.resolve())

    def discard_copy() -> None:
        try:
            destination.unlink()
        except OSError:
            pass  # the primary failure below is what the caller must see

    try:
        shutil.copy2(str(path), str(destination))
        copied = _sha256(destination)
    except OSError as exc:
        discard_copy()
        raise ActionUnavailable(
            f"Quarantine failed; original left in place: {exc}") from exc
    if copied != digest:
        discard_copy()
        raise ActionUnavailable(
            "Quarantine copy failed hash verification; original left in place")
    try:
        path.unlink()
    except OSError as exc:
        discard_copy()
        raise ActionUnavailable(
            f"Quarantine failed; original left in place: {exc}") from exc
    manifest = {"original": original, "sha256": digest,
                "quarantined_at": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"),
                "size_bytes": destination.stat().st_size}
    manifest_path = destination.with_name(destination.name + ".json")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"quarantine_path": str(destination), "manifest_path": str(manifest_path),
            "sha256": digest, "original": original}


def restore_quarantined_file(quarantine_path: str, *,
                             quarantine_dir: Path) -> dict:
    source = Path(quarantine_path)
    if not source.is_file():
        raise ActionUnavailable(f"Quarantined file not found: {quarantine_path}")
    try:
        source.resolve().relative_to(Path(quarantine_dir).resolve())
    except ValueError as exc:
        raise ActionUnavailable(
            f"Refusing to restore a file outside the quarantine folder: "
            f"{quarantine_path}") from exc
    manifest_path = source.with_name(source.name + ".json")
    if not manifest_path.is_file():
        raise ActionUnavailable(
            f"Quarantine manifest missing for {source.name}; restore manually")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        original = Path(manifest["original"])
        expected = str(manifest["sha256"])
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        raise ActionUnavailable(f"Quarantine manifest is unreadable: {exc}") from exc
    if _sha256(source) != expected:
        raise ActionUnavailable(
            "Quarantined file hash changed since quarantine; refusing to restore")
    if _is_protected_location(original, ()):
        raise ActionUnavailable(
            f"Refusing to restore into protected location: {original}")
    if original.exists():
        raise ActionUnavailable(
            f"Cannot restore: {original} already exists; resolve it first")
    if not original.parent.exists():
        raise ActionUnavailable(
            f"Cannot restore: original folder {original.parent} is missing")
    shutil.move(str(source), str(original))
    manifest_path.unlink()
    return {"restored_to": str(original)}


def preserve_evidence(target: str, evidence_dir: Path) -> dict:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = Path(target)
    if path.is_file():
        digest = _sha256(path)
        copy = evidence_dir / f"{stamp}-{digest[:8]}-{path.name}"
        shutil.copy2(path, copy)
        meta = copy.with_name(copy.name + ".json")
        meta.write_text(json.dumps({
            "target": str(path), "copy": str(copy), "sha256": digest,
            "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }, indent=2) + "\n", encoding="utf-8")
        return {"evidence_path": str(meta), "copy": str(copy), "sha256": digest}
    slug = "".join(ch if ch.isalnum() else "-" for ch in str(target))[:60].strip("-")
    record = evidence_dir / f"{stamp}-{slug or 'target'}.json"
    record.write_text(json.dumps({
        "target": str(target), "note": "no file exists at this target",
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }, indent=2) + "\n", encoding="utf-8")
    return {"evidence_path": str(record)}


def block_remote_ip(target: str, *, enabled: bool,
                    runner: callable | None = None) -> dict:
    try:
        address = ipaddress.ip_address(str(target).strip())
    except ValueError as exc:
        raise ValueError(f"Not a valid IP address: {target}") from exc
    if address.is_loopback or address.is_unspecified or address.is_multicast:
        raise ValueError(f"Refusing to block non-unicast address: {address}")
    if not enabled:
        raise ActionUnavailable(
            "Blocking a network destination needs administrator rights; set "
            "BRAIN_SENTINEL_FIREWALL_RULES=on and run Diya elevated")
    rule = f"Diya Sentinel block {address}"
    command = ["netsh", "advfirewall", "firewall", "add", "rule",
               f"name={rule}", "dir=out", "action=block",
               f"remoteip={address}", "enable=yes"]
    run = runner or (lambda argv: subprocess.run(
        argv, capture_output=True, text=True, errors="replace", timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
    result = run(command)
    if result.returncode != 0:
        raise ActionUnavailable(
            f"netsh failed ({result.returncode}): {result.stderr.strip()[:200]}")
    return {"rule": rule, "remote_ip": str(address)}


def build_default_backends(*, firewall_rules: bool, data_dir: Path,
                           protected_paths: tuple[Path, ...] = ()) -> dict:
    quarantine_dir = data_dir / "quarantine"
    return {
        "terminate_process": terminate_process,
        "quarantine_file": lambda target: quarantine_file(
            target, quarantine_dir, protected_paths),
        "preserve_evidence": lambda target: preserve_evidence(
            target, data_dir / "evidence"),
        "block_remote_ip": lambda target: block_remote_ip(
            target, enabled=firewall_rules),
        "restore_file": lambda target: restore_quarantined_file(
            target, quarantine_dir=quarantine_dir),
    }
