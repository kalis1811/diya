"""Create, verify, and restore a consistent local Diya backup."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import BinaryIO
from uuid import uuid4


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FORMAT_VERSION = 1
CONTAINER = "diya-mongodb"
ARCHIVE_NAME = "mongodb.archive.gz"
MANIFEST_NAME = "manifest.json"


class BackupError(RuntimeError):
    pass


def _project_env() -> dict[str, str]:
    values: dict[str, str] = {}
    env_file = PROJECT_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    values.update(os.environ)
    return values


def _configured_path(value: str, default: Path) -> Path:
    path = Path(value) if value else default
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def storage_roots() -> dict[str, Path]:
    """Return local durable roots, avoiding copies of roots inside data/."""
    env = _project_env()
    roots = {
        "data": (PROJECT_ROOT / "data").resolve(),
        "raw": _configured_path(env.get("BRAIN_RAW_DIR", ""),
                                PROJECT_ROOT / "data" / "raw"),
        "index": _configured_path(env.get("BRAIN_INDEX_PATH", ""),
                                  PROJECT_ROOT / "data" / "index"),
    }
    unique: dict[str, Path] = {}
    for label, path in roots.items():
        if any(path == parent or parent in path.parents for parent in unique.values()):
            continue
        unique[label] = path
    return unique


def _database() -> str:
    name = _project_env().get("BRAIN_MONGODB_DATABASE", "diya")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", name):
        raise BackupError("BRAIN_MONGODB_DATABASE contains unsupported characters.")
    return name


def _api_port() -> int:
    value = _project_env().get("BRAIN_API_PORT", "8400")
    try:
        port = int(value)
    except ValueError as exc:
        raise BackupError("BRAIN_API_PORT must be a valid TCP port.") from exc
    if not 1 <= port <= 65535:
        raise BackupError("BRAIN_API_PORT must be between 1 and 65535.")
    return port


def _require_api_stopped() -> None:
    port = _api_port()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            raise BackupError(
                f"Diya appears to be listening on port {port}. Stop Diya before backup or restore.")
    except OSError:
        return


def _docker_command(*args: str, stdout: BinaryIO | None = None,
                    stdin: BinaryIO | None = None) -> None:
    try:
        result = subprocess.run(
            ["docker", *args], stdin=stdin, stdout=stdout or subprocess.PIPE,
            stderr=subprocess.PIPE, check=False, timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BackupError(f"Docker command failed: {exc}") from exc
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()[-1200:]
        raise BackupError(detail or f"Docker exited with status {result.returncode}.")


def _hash_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return size, digest.hexdigest()


def _check_no_symlinks(root: Path) -> None:
    if root.is_symlink():
        raise BackupError(f"Refusing to follow symbolic link: {root}")
    if not root.exists():
        return
    for current, directories, files in os.walk(root, followlinks=False):
        base = Path(current)
        for name in [*directories, *files]:
            candidate = base / name
            if candidate.is_symlink():
                raise BackupError(f"Refusing to follow symbolic link: {candidate}")


def _relative_file_path(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if (path.is_absolute() or not path.parts
            or any(part in {"", ".", ".."} or ":" in part or "\\" in part
                   for part in path.parts)):
        raise BackupError("Backup manifest contains an unsafe local path.")
    return path


def _manifest_path(backup: Path) -> Path:
    path = backup / MANIFEST_NAME
    if not path.is_file() or path.is_symlink():
        raise BackupError("Backup manifest is missing or is not a regular file.")
    return path


def verify_backup(backup: Path) -> dict:
    backup = backup.resolve(strict=True)
    manifest_path = _manifest_path(backup)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BackupError(f"Could not read backup manifest: {exc}") from exc
    if (not isinstance(manifest, dict)
            or manifest.get("format_version") != FORMAT_VERSION
            or manifest.get("database") != _database()):
        raise BackupError("Backup format or database does not match this Diya configuration.")

    archive = backup / ARCHIVE_NAME
    if not archive.is_file() or archive.is_symlink():
        raise BackupError("MongoDB archive is missing or is not a regular file.")
    archive_size, archive_hash = _hash_file(archive)
    if (archive_size <= 0 or archive_size != manifest.get("mongo_archive_bytes")
            or archive_hash != manifest.get("mongo_archive_sha256")):
        raise BackupError("MongoDB archive integrity check failed.")
    try:
        with gzip.open(archive, "rb") as stream:
            if not stream.read(1):
                raise BackupError("MongoDB archive is empty or invalid.")
            while stream.read(1024 * 1024):
                pass  # consume to EOF so gzip checksum/truncation errors are detected
    except (OSError, EOFError) as exc:
        raise BackupError("MongoDB archive is not a valid gzip stream.") from exc

    roots = manifest.get("local_roots")
    files = manifest.get("local_files")
    if not isinstance(roots, dict) or not isinstance(files, list):
        raise BackupError("Backup manifest has invalid local storage entries.")
    _check_no_symlinks(backup / "local")
    current_roots = storage_roots()
    if set(roots) != set(current_roots):
        raise BackupError("Backup local storage layout differs from current configuration.")

    expected_files: set[Path] = set()
    for label, target in current_roots.items():
        if roots[label] != str(target):
            raise BackupError(f"Backup target for local storage root '{label}' changed.")
        archived_root = backup / "local" / label
        if not archived_root.is_dir() or archived_root.is_symlink():
            raise BackupError(f"Backup local storage root '{label}' is missing or unsafe.")
    for record in files:
        if not isinstance(record, dict) or record.get("root") not in roots:
            raise BackupError("Backup manifest has an invalid file record.")
        relative = _relative_file_path(str(record.get("path", "")))
        path = backup / "local" / record["root"] / Path(*relative.parts)
        resolved_root = (backup / "local" / record["root"]).resolve()
        if resolved_root not in path.resolve(strict=True).parents:
            raise BackupError("Backup manifest path escapes its local storage directory.")
        if path.is_symlink() or not path.is_file():
            raise BackupError(f"Backup file is missing or unsafe: {record['root']}/{relative}")
        size, digest = _hash_file(path)
        if size != record.get("bytes") or digest != record.get("sha256"):
            raise BackupError(f"Backup file integrity check failed: {record['root']}/{relative}")
        expected_files.add(path.resolve())
    actual_files = {
        item.resolve()
        for label in roots
        for item in (backup / "local" / label).rglob("*")
        if item.is_file()
    }
    if actual_files != expected_files:
        raise BackupError("Backup contains unlisted local files or is missing manifest entries.")
    return manifest


def create_backup(destination: Path) -> Path:
    _require_api_stopped()
    destination = destination.resolve(strict=True)
    if not destination.is_dir():
        raise BackupError("Backup destination must be an existing directory.")
    roots = storage_roots()
    if any(destination == root or root in destination.parents for root in roots.values()):
        raise BackupError("Choose a backup destination outside Diya's local storage folders.")
    if destination == PROJECT_ROOT or PROJECT_ROOT in destination.parents:
        raise BackupError("Choose a backup destination outside the project directory.")
    for root in roots.values():
        _check_no_symlinks(root)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    final_path = destination / f"diya-{stamp}"
    if final_path.exists():
        final_path = destination / f"diya-{stamp}-{uuid4().hex[:8]}"
    staging = destination / f".diya-staging-{uuid4().hex}"
    staging.mkdir()
    try:
        (staging / "local").mkdir()
        records = []
        for label, source in roots.items():
            local_root = staging / "local" / label
            if source.exists():
                shutil.copytree(source, local_root)
            else:
                local_root.mkdir(parents=True)
            for file in sorted(item for item in local_root.rglob("*") if item.is_file()):
                size, digest = _hash_file(file)
                records.append({
                    "root": label,
                    "path": file.relative_to(local_root).as_posix(),
                    "bytes": size,
                    "sha256": digest,
                })

        archive_path = staging / ARCHIVE_NAME
        with archive_path.open("wb") as archive_stream:
            _docker_command("exec", CONTAINER, "mongodump", "--db", _database(),
                            "--archive", "--gzip", stdout=archive_stream)
        archive_size, archive_hash = _hash_file(archive_path)
        manifest = {
            "format_version": FORMAT_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "database": _database(),
            "local_roots": {label: str(path) for label, path in roots.items()},
            "local_files": records,
            "mongo_archive_bytes": archive_size,
            "mongo_archive_sha256": archive_hash,
        }
        (staging / MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        # Verify before publishing the directory as a complete backup.
        verify_backup(staging)
        staging.rename(final_path)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return final_path


def _stop_mongodb_check() -> None:
    result = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.Running}}", CONTAINER],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=30)
    if result.returncode or result.stdout.decode("utf-8", errors="replace").strip() != "true":
        raise BackupError(f"MongoDB container '{CONTAINER}' must be running.")


def _replace_local_roots(backup: Path, manifest: dict) -> list[tuple[Path, Path | None]]:
    roots = storage_roots()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    swapped: list[tuple[Path, Path | None]] = []
    stages: list[Path] = []
    try:
        for label, target in roots.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            stage = target.parent / f".{target.name}.restore-{uuid4().hex}"
            shutil.copytree(backup / "local" / label, stage)
            stages.append(stage)
        for label, target in roots.items():
            old = target.with_name(f"{target.name}.pre-restore-{timestamp}") if target.exists() else None
            if old and old.exists():
                old = target.with_name(f"{target.name}.pre-restore-{timestamp}-{uuid4().hex[:6]}")
            if old:
                target.rename(old)
            stage = stages.pop(0)
            try:
                stage.rename(target)
            except Exception:
                shutil.rmtree(stage, ignore_errors=True)
                if old and old.exists() and not target.exists():
                    old.rename(target)
                raise
            swapped.append((target, old))
        return swapped
    except Exception:
        for target, old in reversed(swapped):
            failed = target.with_name(f"{target.name}.restore-failed-{uuid4().hex[:6]}")
            if target.exists():
                target.rename(failed)
            if old and old.exists():
                old.rename(target)
            shutil.rmtree(failed, ignore_errors=True)
        for stage in stages:
            shutil.rmtree(stage, ignore_errors=True)
        raise


def _rollback_local_roots(swapped: list[tuple[Path, Path | None]]) -> None:
    for target, old in reversed(swapped):
        failed = target.with_name(f"{target.name}.restore-failed-{uuid4().hex[:6]}")
        if target.exists():
            target.rename(failed)
        if old and old.exists():
            old.rename(target)
        shutil.rmtree(failed, ignore_errors=True)


def restore_backup(backup: Path, *, confirm: bool) -> None:
    if not confirm:
        raise BackupError("Restore requires --confirm-restore; it replaces the configured data and database.")
    _require_api_stopped()
    manifest = verify_backup(backup)
    _stop_mongodb_check()
    safety_file: Path | None = None
    swapped: list[tuple[Path, Path | None]] = []
    try:
        with tempfile.NamedTemporaryFile(prefix=".diya-mongo-before-restore-", suffix=".gz",
                                         dir=Path(backup).resolve().parent,
                                         delete=False) as stream:
            safety_file = Path(stream.name)
            _docker_command("exec", CONTAINER, "mongodump", "--db", _database(),
                            "--archive", "--gzip", stdout=stream)
        swapped = _replace_local_roots(backup, manifest)
    except Exception:
        if swapped:
            _rollback_local_roots(swapped)
        if safety_file and safety_file.exists():
            safety_file.unlink()
        raise

    try:
        with (backup / ARCHIVE_NAME).open("rb") as archive_stream:
            _docker_command("exec", "-i", CONTAINER, "mongorestore", "--drop",
                            "--archive", "--gzip", stdin=archive_stream)
    except Exception as restore_error:
        _rollback_local_roots(swapped)
        try:
            with safety_file.open("rb") as safety_stream:
                _docker_command("exec", "-i", CONTAINER, "mongorestore", "--drop",
                                "--archive", "--gzip", stdin=safety_stream)
        except Exception as rollback_error:
            raise BackupError(
                f"Restore failed ({restore_error}); database rollback also failed "
                f"({rollback_error}). Keep this recovery archive: {safety_file}") from rollback_error
        safety_file.unlink()
        raise BackupError(f"Restore failed; previous data was reinstated: {restore_error}") from restore_error
    else:
        safety_file.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    backup_parser = subparsers.add_parser("backup", help="create a verified backup")
    backup_parser.add_argument("--destination", type=Path, required=True,
                               help="existing backup directory, preferably encrypted external storage")
    verify_parser = subparsers.add_parser("verify", help="verify a backup without restoring it")
    verify_parser.add_argument("backup", type=Path)
    restore_parser = subparsers.add_parser("restore", help="restore a verified backup")
    restore_parser.add_argument("backup", type=Path)
    restore_parser.add_argument("--confirm-restore", action="store_true",
                                 help="confirm replacement of current local data and MongoDB")
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            result = create_backup(args.destination)
            print(f"Backup created and verified: {result}")
        elif args.command == "verify":
            manifest = verify_backup(args.backup)
            print(f"Backup verified: {manifest['created_at']}; {len(manifest['local_files'])} local files")
        else:
            restore_backup(args.backup, confirm=args.confirm_restore)
            print("Backup restored. Keep the .pre-restore-* directories until Diya is checked.")
        return 0
    except (BackupError, OSError, shutil.Error) as exc:
        print(f"Backup operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
