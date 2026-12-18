import sqlite3
import subprocess
from pathlib import Path

import pytest

from smartstock import database_backup


def _make_database(path: Path, value: str = "before") -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TABLE IF NOT EXISTS sample (id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
        connection.execute("DELETE FROM sample")
        connection.execute("INSERT INTO sample (id, value) VALUES (1, ?)", (value,))
        connection.commit()
    finally:
        connection.close()


def _read_value(path: Path) -> str:
    connection = sqlite3.connect(path)
    try:
        return connection.execute("SELECT value FROM sample WHERE id = 1").fetchone()[0]
    finally:
        connection.close()


def test_sqlite_backup_captures_committed_wal_data_and_verifies_archive(tmp_path):
    source = tmp_path / "source.db"
    connection = sqlite3.connect(source)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
        connection.execute("INSERT INTO sample (id, value) VALUES (1, 'committed-in-wal')")
        connection.commit()

        destination = tmp_path / "backups" / "source.backup"
        result = database_backup.backup_database(f"sqlite:///{source}", destination)

        assert result["dialect"] == "sqlite"
        assert result["verified"] is True
        assert result["size_bytes"] > 0
        assert destination.is_file()
        assert _read_value(destination) == "committed-in-wal"
    finally:
        connection.close()


def test_sqlite_backup_refuses_to_overwrite_existing_file(tmp_path):
    source = tmp_path / "source.db"
    _make_database(source)
    destination = tmp_path / "existing.backup"
    destination.write_bytes(b"keep-this-file")

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        database_backup.backup_database(f"sqlite:///{source}", destination)

    assert destination.read_bytes() == b"keep-this-file"


def test_sqlite_restore_requires_explicit_replace_and_restores_verified_snapshot(tmp_path):
    source = tmp_path / "source.db"
    _make_database(source, "from-backup")
    backup = tmp_path / "source.backup"
    database_backup.backup_database(f"sqlite:///{source}", backup)
    _make_database(source, "newer-live-value")

    with pytest.raises(FileExistsError, match="--replace-existing"):
        database_backup.restore_database(f"sqlite:///{source}", backup)

    assert _read_value(source) == "newer-live-value"

    result = database_backup.restore_database(
        f"sqlite:///{source}", backup, replace_existing=True
    )
    assert result["restored"] is True
    assert _read_value(source) == "from-backup"


def test_corrupt_sqlite_backup_is_rejected_before_target_changes(tmp_path):
    target = tmp_path / "target.db"
    _make_database(target, "keep-target")
    corrupt = tmp_path / "corrupt.backup"
    corrupt.write_bytes(b"not-a-sqlite-database")

    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        database_backup.restore_database(
            f"sqlite:///{target}", corrupt, replace_existing=True
        )

    assert _read_value(target) == "keep-target"


def test_sqlite_restore_creates_new_target_without_replace_flag(tmp_path):
    source = tmp_path / "source.db"
    _make_database(source, "restored")
    backup = tmp_path / "source.backup"
    database_backup.backup_database(f"sqlite:///{source}", backup)
    target = tmp_path / "new-target.db"

    result = database_backup.restore_database(f"sqlite:///{target}", backup)

    assert result["restored"] is True
    assert _read_value(target) == "restored"


def test_sqlite_backup_rejects_in_memory_database(tmp_path):
    with pytest.raises(ValueError, match="file-backed"):
        database_backup.backup_database("sqlite:///:memory:", tmp_path / "memory.backup")


def test_sqlite_backup_rejects_symlinked_source(tmp_path):
    source = tmp_path / "source.db"
    _make_database(source)
    link = tmp_path / "source-link.db"
    try:
        link.symlink_to(source)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are not available on this platform")

    with pytest.raises(ValueError, match="symbolic links"):
        database_backup.backup_database(f"sqlite:///{link}", tmp_path / "backup.db")


def test_postgresql_backup_uses_custom_archive_and_keeps_password_out_of_argv(
    tmp_path, monkeypatch
):
    calls = []

    monkeypatch.setattr(database_backup.shutil, "which", lambda name: f"/mock/{name}")

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        if command[0] == "/mock/pg_dump":
            output = Path(command[command.index("--file") + 1])
            output.write_bytes(b"custom-format-archive")
        elif command[0] == "/mock/pg_restore" and "--list" in command:
            assert Path(command[-1]).read_bytes() == b"custom-format-archive"
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(database_backup.subprocess, "run", fake_run)
    destination = tmp_path / "postgres.backup"
    url = "postgresql+psycopg://smartstock:s3cr3t@localhost:5432/smartstock"

    result = database_backup.backup_database(url, destination)

    assert result["dialect"] == "postgresql"
    assert result["verified"] is True
    assert len(calls) == 2
    for command, kwargs in calls:
        assert "s3cr3t" not in " ".join(command)
        assert kwargs["env"]["PGPASSWORD"] == "s3cr3t"
    assert "--format=custom" in calls[0][0]


def test_postgresql_restore_requires_explicit_replace_and_is_transactional(
    tmp_path, monkeypatch
):
    calls = []
    monkeypatch.setattr(database_backup.shutil, "which", lambda name: f"/mock/{name}")

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(database_backup.subprocess, "run", fake_run)
    archive = tmp_path / "postgres.backup"
    archive.write_bytes(b"custom-format-archive")
    url = "postgresql+psycopg://smartstock:s3cr3t@localhost:5432/smartstock"

    with pytest.raises(ValueError, match="--replace-existing"):
        database_backup.restore_database(url, archive)

    assert calls == []

    result = database_backup.restore_database(url, archive, replace_existing=True)

    assert result["restored"] is True
    assert len(calls) == 2  # archive verification, then the actual restore
    restore_command, restore_kwargs = calls[-1]
    assert "--single-transaction" in restore_command
    assert "--clean" in restore_command
    assert "--if-exists" in restore_command
    assert "s3cr3t" not in " ".join(restore_command)
    assert restore_kwargs["env"]["PGPASSWORD"] == "s3cr3t"


def test_postgresql_backup_reports_missing_client_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(database_backup.shutil, "which", lambda _name: None)

    with pytest.raises(RuntimeError, match="pg_dump is required"):
        database_backup.backup_database(
            "postgresql+psycopg://localhost:5432/smartstock",
            tmp_path / "postgres.backup",
        )



def test_cli_database_backup_and_restore_commands(tmp_path, monkeypatch, capsys):
    import sys

    from smartstock import cli

    source = tmp_path / "source.db"
    _make_database(source, "cli-roundtrip")
    backup = tmp_path / "cli.backup"
    monkeypatch.setattr(cli, "DATABASE_URL", f"sqlite:///{source}")
    monkeypatch.setattr(
        sys, "argv", ["smartstock", "db-backup", "--output", str(backup)]
    )
    cli.main()

    restored = tmp_path / "restored.db"
    monkeypatch.setattr(cli, "DATABASE_URL", f"sqlite:///{restored}")
    monkeypatch.setattr(
        sys, "argv", ["smartstock", "db-restore", "--backup", str(backup)]
    )
    cli.main()

    assert _read_value(restored) == "cli-roundtrip"
    output = capsys.readouterr().out
    assert "Verified sqlite backup:" in output
    assert "Restored sqlite database" in output
