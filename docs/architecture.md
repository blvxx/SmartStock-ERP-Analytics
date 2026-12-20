# Architecture and design decisions

- **Source boundary:** 1C exports CSV UTF-8; the deterministic demo generator provides the same contract.
- **Source identity:** sales use `(source_document_id, source_line_number)`; inventory snapshots use `(snapshot_date, product_id, warehouse_id)`.
- **Validation:** required schema, parseable dates, finite numeric values, positive integer line numbers, signed operation rules, duplicate source keys and reference integrity.
- **Delivery identity:** canonical JSON manifests are SHA-256 hashed. The `source_batches` registry stores a stable batch ID, first/last-seen timestamps and delivery count; exact manifest replays are flagged in ETL history.
- **Raw staging:** exact source CSV bytes are archived in `source_batch_files`, keyed by batch and filename. SHA-256 and size are rechecked after reading the file to prevent a time-of-check/time-of-use mismatch. Existing archived payloads are immutable; an identical replay reuses the stored object rather than writing another copy. Batch restore verifies all members and destination conflicts before writing, rejects symbolic links anywhere in the destination path (including the target directory and parent components), creates files exclusively without overwriting, and rolls back files created by the restore if a write fails.
- **Schema evolution:** revision `20261204_0004` replaces legacy pandas-created tables with typed, keyed tables. Existing rows are copied forward and the old tables remain as `_legacy_0004_*` backups; subsequent ETL runs no longer create or replace table DDL. Revision `20261218_0016` adds a nullable JSON schema-drift summary to each ETL audit record.
- **Load semantics:** source entities use dialect-native SQLite/PostgreSQL upserts inside a transaction. Re-delivery updates matching business keys instead of inserting duplicates. Product and warehouse master data are merged; historical facts are not deleted when absent from a later file.
- **Derived layer:** ABC/XYZ, replenishment and forecast tables are rebuilt from the accepted source set. These are analytical projections, not source-of-record entities.
- **Transform:** signed returns are retained for financial reporting; forecasts, replenishment demand and XYZ variability use gross SALE demand only.
- **Storage:** SQLAlchemy URL selects SQLite (local default) or PostgreSQL. Alembic versions the audit, source registry/archive, source entities and analytical marts. Source business keys are primary keys; source upserts are database-enforced. Derived refreshes use transactional delete-and-insert, preserving table DDL and indexes. Reconciliation snapshots are stored as JSON on each ETL run (revision `20261218_0017`).
- **Database recovery:** `database_backup.py` uses SQLite's online backup API and `PRAGMA quick_check`, or PostgreSQL custom-format `pg_dump` archives verified by `pg_restore --list`. Backup files are never overwritten. Restoring an existing SQLite file or any PostgreSQL target requires explicit `--replace-existing`; PostgreSQL object cleanup and restore run in one transaction. See `docs/database_backup_restore.md`.
- **Serving:** Streamlit reads persisted tables; Alembic revision `20261204_0007` publishes Power BI-friendly views: fact sales joined to product/warehouse labels, fact inventory with valuation, inventory economics, and product/warehouse dimensions. Views preserve a clean semantic boundary without copying source facts. Composite indexes cover sales date/product and warehouse/date filters, inventory latest-snapshot access, replenishment risk filters, forecast timelines and reject-source drilldowns.
- **Auditability:** every ETL execution records status, timestamps, sales-only legacy counters, per-entity reconciliation counts, source batch ID, replay flag, input file sizes and SHA-256 hashes; failures are persisted with a bounded error message. The four required entities reconcile source rows to accepted plus validation/reference rejects. Optional supplier terms and open purchase-order files have separate row balances and reason-code rejection counts; they remain outside core totals and do not copy source cell values into the reconciliation snapshot. Original bytes can be retrieved by batch ID for investigation or deterministic reprocessing.
- **Reliability:** deterministic synthetic data, unit tests, SQLite round-trip tests, PostgreSQL service integration tests and GitHub Actions.

## Transaction boundary

Each call to `load_frames` runs in one database transaction. A failure during an upsert or derived-table rebuild rolls back that load batch. The current pipeline reads complete CSV extracts and rebuilds derived marts. An optional source watermark records the upper cursor represented by the delivered extract, but does not yet cause the project to query 1C or filter rows incrementally. A production adapter should capture a stable upper bound, request changes from the previous watermark minus an overlap window through that bound, include late-arriving records, and advance only after reconciliation. Source delivery registration is committed separately so the arrival of a failed batch remains auditable. The load and checkpoint commits are separate: a crash between them can cause a harmless replay, never a skipped cursor range. A failure-injection regression test aborts a late derived-table write to verify that earlier source upserts and mart rebuilds roll back together and the checkpoint remains unchanged. A CLI integration test exercises `smartstock restore` against a generated archived batch and verifies exact restored bytes.

## ETL operations summary

`smartstock history` reads the existing ETL audit, source batch and source checkpoint
records without changing pipeline state. It presents run duration, replay/delivery metadata,
requested/current watermark and whether that run advanced the checkpoint, together with
sales-row acceptance, aggregate rejected rows, source schema drift and output counts. The CLI is read-only and
limits results to 100 runs. `sales_source_rows` and `sales_accepted_rows` are explicitly
sales-only; `all_entity_rejected_rows` aggregates rejects from sales, products, warehouses
and inventory, so the two groups are not presented as a single reconciliation equation. Schema drift distinguishes missing required columns, additive columns not yet consumed by the ETL contract, and incompatible types. The complete raw CSV remains in the immutable source archive; only contract-owned columns are passed to versioned SQL tables.

The Streamlit **Сверка и методология** page displays the latest persisted row balance and the shared KPI catalogue. This is an internal consistency check of the loaded extract, not a reconciliation against an external 1C standard report.

## Production gaps

- Add operational migration/rollback procedures for the versioned schema.
- Add archive retention policies, external object storage for large source extracts and restricted access; the current database BLOB archive is intended for portfolio-scale data, not unbounded production volumes. The analytical schema is versioned through Alembic revision `20261204_0004`.
- Implement a configuration-specific 1C extractor using a stable watermark, overlap window, captured upper bound, and explicit change/deletion handling; the current checkpoint is a persistence contract, not a live 1C connector.
- Contract tests against a real 1C configuration (УТ/УНФ/ERP) and reconciliations against standard reports.
- Define encrypted off-site backup retention, PostgreSQL WAL/PITR, monitoring, role separation and deployment hardening. The repository exercises logical/file backup and restore, but does not configure point-in-time recovery.
