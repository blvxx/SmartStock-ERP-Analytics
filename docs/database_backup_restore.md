# Database backup and restore runbook

This runbook covers the **database** used by the analytics pipeline. It is separate from `smartstock restore`, which restores immutable CSV source batches from the database archive.

## Supported formats

| Database | Backup format | Verification |
|---|---|---|
| SQLite | Consistent SQLite database snapshot | `PRAGMA quick_check` |
| PostgreSQL | Custom-format `pg_dump` archive | `pg_restore --list` |

SQLite uses Python's built-in online backup API. It snapshots committed state and works with databases using WAL mode; it does not copy an open database file byte-for-byte. PostgreSQL uses the `pg_dump` and `pg_restore` client programs, which must be installed and available on `PATH`. Use client tools from the same major PostgreSQL version as the target server (the CI recovery drill uses PostgreSQL 18 for both the service and client).

Every backup is written to a new file. Existing backup files and symbolic-link paths are rejected rather than overwritten. The destination is published only after the backup passes its format-specific verification.

## SQLite

Create a backup of the configured database:

```bash
smartstock db-backup --output backups/smartstock.sqlite.backup
```

Restore into a new database file by pointing `DATABASE_URL` at the new location:

```bash
DATABASE_URL=sqlite:////absolute/path/smartstock-restored.db \
  smartstock db-restore --backup backups/smartstock.sqlite.backup
```

To replace an existing database file, pass the explicit destructive-operation flag:

```bash
smartstock db-restore \
  --backup backups/smartstock.sqlite.backup \
  --replace-existing
```

The existing file is not modified when the flag is omitted. Restore verifies the backup before opening the target and checks the restored database afterward. Stop application processes that use the database before restoring it; do not run a restore concurrently with ETL or dashboard writes.

## PostgreSQL

Create a custom-format backup:

```bash
smartstock db-backup --output backups/smartstock-postgres.dump
```

Restore into the configured PostgreSQL database:

```bash
smartstock db-restore \
  --backup backups/smartstock-postgres.dump \
  --replace-existing
```

PostgreSQL restore always requires `--replace-existing`, because the target database is an existing PostgreSQL database even when it contains no SmartStock tables. The command uses `pg_restore --clean --if-exists --single-transaction --exit-on-error`: restored objects are replaced in one transaction, and a restore error rolls that transaction back. It does not drop or recreate the database itself. The target database must already exist, and the configured role must have sufficient privileges to replace its objects.

The connection password is passed to the PostgreSQL client through the child process environment, not as a command-line argument. Keep `.env`, shell history, process environments and backup files protected; prefer a protected secret store or libpq `.pgpass` file for operational deployments.

## Recovery drill

A repeatable drill should use an isolated target, never the only copy of a working database:

1. Generate a fresh backup and confirm that the command reports it as verified.
2. Create an empty, isolated database or SQLite file.
3. Restore the backup to that target.
4. Run `smartstock history --limit 1` against the restored database, or query known business tables and compare row counts/checksums with the source.
5. Record the backup timestamp, source database, archive size, restore result and elapsed time.

GitHub Actions exercises SQLite backup/restore and PostgreSQL custom-format backup/restore against isolated test databases. Automated tests also cover refusal to overwrite files, refusal to replace a database without explicit approval, corrupted SQLite archives, WAL-mode snapshots, missing PostgreSQL client tools and password redaction from process arguments.

## Operational boundaries

- These are full logical/database-file backups, not point-in-time recovery. PostgreSQL WAL archiving, point-in-time recovery, replicas and managed snapshot policies are not configured here.
- The project does not encrypt backup files. Store them outside Git in encrypted, access-controlled storage and define retention/off-site copy policies before using real business data.
- A successful archive verification proves that the backup can be parsed and, for SQLite, that its pages pass an integrity check. A successful restore drill is still required to prove operational recoverability.
- All datasets in this repository remain synthetic. Do not commit production database dumps or real 1C exports.
