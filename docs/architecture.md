# Architecture and design decisions

- **Source boundary:** 1C exports CSV UTF-8; the deterministic demo generator provides the same contract.
- **Source identity:** sales use `(source_document_id, source_line_number)`; inventory snapshots use `(snapshot_date, product_id, warehouse_id)`.
- **Validation:** required schema, parseable dates, finite numeric values, positive integer line numbers, signed operation rules, duplicate source keys and reference integrity.
- **Load semantics:** source entities use dialect-native SQLite/PostgreSQL upserts inside a transaction. Re-delivery updates matching business keys instead of inserting duplicates. Product and warehouse master data are merged; historical facts are not deleted when absent from a later file.
- **Derived layer:** ABC/XYZ, replenishment and forecast tables are rebuilt from the accepted source set. These are analytical projections, not source-of-record entities.
- **Transform:** signed returns are retained for financial reporting; forecasts, replenishment demand and XYZ variability use gross SALE demand only.
- **Storage:** SQLAlchemy URL selects SQLite (local default) or PostgreSQL. Unique indexes enforce source business keys at the database layer. Alembic currently versions the ETL audit table; source and analytical table DDL remains ETL-managed.
- **Serving:** Streamlit reads persisted tables; SQL examples document a star-schema target.
- **Auditability:** every ETL execution records status, timestamps, row counts, input file sizes and SHA-256 hashes; failures are persisted with a bounded error message.
- **Reliability:** deterministic synthetic data, unit tests, SQLite round-trip tests, PostgreSQL service integration tests and GitHub Actions.

## Transaction boundary

Each call to `load_frames` runs in one database transaction. A failure during an upsert or derived-table rebuild rolls back that load batch. The current pipeline reads complete CSV extracts and rebuilds derived marts; it is not yet a streaming or watermark-based incremental extractor.

## Production gaps

- Extend Alembic migrations to every source and analytical table, then add controlled deployment/rollback.
- Alembic-managed versioned schema and controlled deployment/rollback.
- Staging tables and explicit source delivery manifests with replay controls.
- True incremental 1C extraction using a stable watermark and overlap window.
- Contract tests against a real 1C configuration (УТ/УНФ/ERP) and reconciliations against standard reports.
- Secrets management, role separation, backups, metrics/alerts and deployment hardening.
