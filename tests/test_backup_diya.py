import gzip
import json
import gzip

import pytest

from scripts import backup_diya


def make_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_diya, "_project_env", lambda: {})
    roots = backup_diya.storage_roots()
    backup = tmp_path / "diya-backup"
    (backup / "local").mkdir(parents=True)
    records = []
    for label in roots:
        local = backup / "local" / label
        local.mkdir()
        source = local / "sample.txt"
        source.write_text(f"data for {label}", encoding="utf-8")
        size, digest = backup_diya._hash_file(source)
        records.append({"root": label, "path": "sample.txt",
                        "bytes": size, "sha256": digest})
    archive = backup / backup_diya.ARCHIVE_NAME
    archive.write_bytes(gzip.compress(b"test archive"))
    archive_size, archive_hash = backup_diya._hash_file(archive)
    manifest = {
        "format_version": backup_diya.FORMAT_VERSION,
        "created_at": "2026-11-16T00:00:00+00:00",
        "database": "diya",
        "local_roots": {name: str(path) for name, path in roots.items()},
        "local_files": records,
        "mongo_archive_bytes": archive_size,
        "mongo_archive_sha256": archive_hash,
    }
    (backup / backup_diya.MANIFEST_NAME).write_text(
        json.dumps(manifest), encoding="utf-8")
    return backup, manifest


def test_verify_backup_checks_local_and_database_hashes(tmp_path, monkeypatch):
    backup, manifest = make_backup(tmp_path, monkeypatch)

    assert backup_diya.verify_backup(backup) == manifest

    sample = next((backup / "local").rglob("sample.txt"))
    sample.write_text("changed", encoding="utf-8")
    with pytest.raises(backup_diya.BackupError, match="integrity check failed"):
        backup_diya.verify_backup(backup)


def test_verify_backup_rejects_path_traversal(tmp_path, monkeypatch):
    backup, manifest = make_backup(tmp_path, monkeypatch)
    manifest["local_files"][0]["path"] = "../outside.txt"
    (backup / backup_diya.MANIFEST_NAME).write_text(
        json.dumps(manifest), encoding="utf-8")

    with pytest.raises(backup_diya.BackupError, match="unsafe local path"):
        backup_diya.verify_backup(backup)


def test_local_restore_swaps_data_and_can_roll_back(tmp_path, monkeypatch):
    target = tmp_path / "live-data"
    target.mkdir()
    (target / "old.txt").write_text("old", encoding="utf-8")
    monkeypatch.setattr(backup_diya, "storage_roots", lambda: {"data": target})
    backup = tmp_path / "backup"
    local = backup / "local" / "data"
    local.mkdir(parents=True)
    (local / "new.txt").write_text("new", encoding="utf-8")

    swapped = backup_diya._replace_local_roots(backup, {})

    assert (target / "new.txt").read_text(encoding="utf-8") == "new"
    backup_diya._rollback_local_roots(swapped)
    assert (target / "old.txt").read_text(encoding="utf-8") == "old"
    assert not (target / "new.txt").exists()


def test_create_backup_publishes_a_verified_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_diya, "_project_env", lambda: {})
    source = tmp_path / "source"
    source.mkdir()
    (source / "notes.txt").write_text("personal note", encoding="utf-8")
    monkeypatch.setattr(backup_diya, "storage_roots", lambda: {"data": source})
    monkeypatch.setattr(backup_diya, "_require_api_stopped", lambda: None)

    def fake_docker(*args, stdout=None, stdin=None):
        assert args == ("exec", "diya-mongodb", "mongodump", "--db", "diya",
                        "--archive", "--gzip")
        stdout.write(gzip.compress(b"disposable test Mongo archive"))

    monkeypatch.setattr(backup_diya, "_docker_command", fake_docker)
    destination = tmp_path / "backup-drive"
    destination.mkdir()

    backup = backup_diya.create_backup(destination)

    manifest = backup_diya.verify_backup(backup)
    assert manifest["local_files"][0]["path"] == "notes.txt"
    assert (backup / "local" / "data" / "notes.txt").read_text(encoding="utf-8") == "personal note"


def test_restore_requires_confirmation_before_touching_data(tmp_path, monkeypatch):
    backup, _ = make_backup(tmp_path, monkeypatch)
    monkeypatch.setattr(backup_diya, "_require_api_stopped", lambda: None)
    with pytest.raises(backup_diya.BackupError, match="requires --confirm-restore"):
        backup_diya.restore_backup(backup, confirm=False)


def test_restore_installs_backup_and_preserves_previous_local_data(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_diya, "_project_env", lambda: {})
    target = tmp_path / "live-data"
    target.mkdir()
    (target / "old.txt").write_text("old", encoding="utf-8")
    monkeypatch.setattr(backup_diya, "storage_roots", lambda: {"data": target})
    backup = tmp_path / "backup"
    local = backup / "local" / "data"
    local.mkdir(parents=True)
    (local / "new.txt").write_text("new", encoding="utf-8")
    archive = backup / backup_diya.ARCHIVE_NAME
    archive.write_bytes(gzip.compress(b"new Mongo archive"))
    archive_size, archive_hash = backup_diya._hash_file(archive)
    size, digest = backup_diya._hash_file(local / "new.txt")
    (backup / backup_diya.MANIFEST_NAME).write_text(json.dumps({
        "format_version": backup_diya.FORMAT_VERSION,
        "created_at": "2026-11-16T00:00:00+00:00",
        "database": "diya",
        "local_roots": {"data": str(target)},
        "local_files": [{"root": "data", "path": "new.txt",
                         "bytes": size, "sha256": digest}],
        "mongo_archive_bytes": archive_size,
        "mongo_archive_sha256": archive_hash,
    }), encoding="utf-8")
    monkeypatch.setattr(backup_diya, "_require_api_stopped", lambda: None)
    monkeypatch.setattr(backup_diya, "_stop_mongodb_check", lambda: None)
    restores = []

    def fake_docker(*args, stdout=None, stdin=None):
        if "mongodump" in args:
            stdout.write(gzip.compress(b"previous Mongo archive"))
        else:
            restores.append(gzip.decompress(stdin.read()))

    monkeypatch.setattr(backup_diya, "_docker_command", fake_docker)

    backup_diya.restore_backup(backup, confirm=True)

    assert (target / "new.txt").read_text(encoding="utf-8") == "new"
    previous = list(tmp_path.glob("live-data.pre-restore-*"))
    assert len(previous) == 1
    assert (previous[0] / "old.txt").read_text(encoding="utf-8") == "old"
    assert restores == [b"new Mongo archive"]
