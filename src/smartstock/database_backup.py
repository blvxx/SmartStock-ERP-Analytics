"""Safe database backup and restore helpers for SQLite and PostgreSQL."""

from __future__ import annotations

import os
import shutil
import sqlite3
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy.engine import URL, make_url


def _absolute_path(value: str | Path) -> Path:
    return Path(value).expanduser().absolute()


def _reject_symlink_components(path: Path) -> None:
    """Reject symlinks in every existing component, including the leaf."""
    absolute = _absolute_path(path)
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(mode):
            raise ValueError(f"Path must not contain symbolic links: {current}")


def _prepare_parent(path: Path) -> None:
    _reject_symlink_components(path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    _reject_symlink_components(path.parent)
    if not path.parent.is_dir():
        raise NotADirectoryError(path.parent)


def _new_destination(path: str | Path) -> Path:
    destination = _absolute_path(path)
    _prepare_parent(destination)
    _reject_symlink_components(destination)
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite existing backup: {destination}")
    return destination


def _temporary_file(destination: Path) -> Path:
    descriptor, name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    os.close(descriptor)
    os.chmod(name, 0o600)
    return Path(name)


def _publish_without_overwrite(temporary: Path, destination: Path) -> None:
    """Atomically publish a complete file without replacing a racing writer."""
    try:
        os.link(temporary, destination)
    except FileExistsError:
        raise FileExistsError(
            f"Refusing to overwrite existing backup: {destination}"
        ) from None
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _sync_file(path: Path) -> None:
    # fsync requires a writable descriptor on some platforms.
    with path.open("rb+") as stream:
        stream.flush()
        os.fsync(stream.fileno())


def _sqlite_database_path(database_url: str) -> Path:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        raise ValueError("A SQLite DATABASE_URL is required")
    database = url.database
    if not database or database == ":memory:" or database.startswith("file::memory:"):
        raise ValueError("Database backup requires a file-backed SQLite database")
    path = _absolute_path(database)
    _reject_symlink_components(path)
    if not path.is_file():
        raise FileNotFoundError(f"SQLite database file does not exist: {path}")
    return path


def _sqlite_readonly_connection(path: Path) -> sqlite3.Connection:
    uri = f"{path.resolve().as_uri()}?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=30)


def _quick_check(connection: sqlite3.Connection) -> None:
    rows = connection.execute("PRAGMA quick_check").fetchall()
    if rows != [("ok",)]:
        detail = "; ".join(str(row[0]) for row in rows[:5])
        raise ValueError(f"SQLite integrity check failed: {detail or 'no result'}")


def _verify_sqlite_file(path: Path) -> None:
    _reject_symlink_components(path)
    if not path.is_file():
        raise FileNotFoundError(f"SQLite backup file does not exist: {path}")
    try:
        connection = _sqlite_readonly_connection(path)
        try:
            _quick_check(connection)
        finally:
            connection.close()
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"SQLite backup is unreadable: {exc}") from exc


def _postgres_connection(database_url: str) -> tuple[str, dict[str, str]]:
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise ValueError("A PostgreSQL DATABASE_URL is required")
    query: dict[str, Any] = dict(url.query)
    query.pop("password", None)
    # URL.set(password=None) preserves an existing password; rebuild the DSN
    # so the secret is not present in the child process command-line arguments.
    safe_url = URL.create(
        drivername="postgresql",
        username=url.username,
        host=url.host,
        port=url.port,
        database=url.database,
        query=query,
    ).render_as_string(hide_password=False)
    environment = os.environ.copy()
    if url.password is not None:
        environment["PGPASSWORD"] = url.password
    return safe_url, environment


def _run_postgres_tool(tool: str, arguments: list[str], environment: dict[str, str]) -> None:
    executable = shutil.which(tool)
    if executable is None:
        raise RuntimeError(
            f"{tool} is required for PostgreSQL backup/restore; install PostgreSQL client tools"
        )
    try:
        subprocess.run(
            [executable, *arguments],
            check=True,
            capture_output=True,
            text=True,
            env=environment,
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(f"{tool} failed: {detail[-1500:]}") from exc


def _verify_postgres_archive(path: Path, environment: dict[str, str]) -> None:
    _run_postgres_tool("pg_restore", ["--list", str(path)], environment)


def backup_database(database_url: str, destination: str | Path) -> dict[str, Any]:
    """Create and verify a new SQLite or PostgreSQL backup without overwriting files.

    SQLite uses the online backup API, so the snapshot includes committed data even
    when the source database is in WAL mode. PostgreSQL uses a custom-format pg_dump
    archive and validates its table of contents with pg_restore --list.
    """
    url = make_url(database_url)
    dialect = url.get_backend_name()
    target = _new_destination(destination)
    temporary = _temporary_file(target)
    try:
        if dialect == "sqlite":
            source_path = _sqlite_database_path(database_url)
            source = _sqlite_readonly_connection(source_path)
            backup = sqlite3.connect(str(temporary), timeout=30)
            try:
                source.backup(backup, pages=256, sleep=0.1)
                _quick_check(backup)
            finally:
                backup.close()
                source.close()
            _verify_sqlite_file(temporary)
        elif dialect == "postgresql":
            connection_string, environment = _postgres_connection(database_url)
            _run_postgres_tool(
                "pg_dump",
                [
                    "--format=custom",
                    "--no-owner",
                    "--no-acl",
                    "--file",
                    str(temporary),
                    "--dbname",
                    connection_string,
                ],
                environment,
            )
            if not temporary.is_file() or temporary.stat().st_size == 0:
                raise ValueError("pg_dump produced an empty backup archive")
            _verify_postgres_archive(temporary, environment)
        else:
            raise ValueError(f"Unsupported database dialect: {dialect}")

        _sync_file(temporary)
        _publish_without_overwrite(temporary, target)
        return {
            "dialect": dialect,
            "path": str(target),
            "size_bytes": target.stat().st_size,
            "verified": True,
        }
    except Exception as exc:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        if isinstance(exc, sqlite3.DatabaseError):
            raise ValueError(f"SQLite backup failed: {exc}") from exc
        raise


def restore_database(
    database_url: str,
    backup_path: str | Path,
    *,
    replace_existing: bool = False,
) -> dict[str, Any]:
    """Restore a verified backup. Replacing an existing database is explicit."""
    archive = _absolute_path(backup_path)
    _reject_symlink_components(archive)
    if not archive.is_file():
        raise FileNotFoundError(f"Database backup does not exist: {archive}")

    url = make_url(database_url)
    dialect = url.get_backend_name()
    if dialect == "sqlite":
        target = _absolute_path(_sqlite_database_path_for_restore(database_url))
        _reject_symlink_components(target)
        if archive.resolve() == target.resolve():
            raise ValueError("Backup file and target database must be different files")
        existed = target.exists()
        if existed and not replace_existing:
            raise FileExistsError(
                "Target SQLite database already exists; pass --replace-existing to replace it"
            )
        if existed and not target.is_file():
            raise ValueError(f"Target SQLite database is not a regular file: {target}")
        _prepare_parent(target)
        _verify_sqlite_file(archive)

        source = _sqlite_readonly_connection(archive)
        destination = None
        created_identity: tuple[int, int] | None = None
        try:
            destination = sqlite3.connect(str(target), timeout=30)
            if not existed:
                info = target.lstat()
                created_identity = (info.st_dev, info.st_ino)
            source.backup(destination, pages=256, sleep=0.1)
            destination.commit()
            _quick_check(destination)
        except Exception as exc:
            if destination is not None:
                destination.close()
                destination = None
            if not existed and created_identity is not None:
                try:
                    current = target.lstat()
                    if (current.st_dev, current.st_ino) == created_identity:
                        target.unlink()
                except FileNotFoundError:
                    pass
            if isinstance(exc, sqlite3.DatabaseError):
                raise ValueError(f"SQLite restore failed: {exc}") from exc
            raise
        finally:
            source.close()
            if destination is not None:
                destination.close()
        return {
            "dialect": dialect,
            "restored": True,
            "path": str(target),
            "size_bytes": target.stat().st_size,
        }

    if dialect == "postgresql":
        if not replace_existing:
            raise ValueError(
                "PostgreSQL restore modifies the target database; pass --replace-existing"
            )
        connection_string, environment = _postgres_connection(database_url)
        _verify_postgres_archive(archive, environment)
        _run_postgres_tool(
            "pg_restore",
            [
                "--exit-on-error",
                "--single-transaction",
                "--clean",
                "--if-exists",
                "--no-owner",
                "--no-acl",
                "--dbname",
                connection_string,
                str(archive),
            ],
            environment,
        )
        return {
            "dialect": dialect,
            "restored": True,
            "backup": str(archive),
            "verified": True,
        }

    raise ValueError(f"Unsupported database dialect: {dialect}")


def _sqlite_database_path_for_restore(database_url: str) -> str:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        raise ValueError("A SQLite DATABASE_URL is required")
    database = url.database
    if not database or database == ":memory:" or database.startswith("file::memory:"):
        raise ValueError("Database restore requires a file-backed SQLite database")
    return database
