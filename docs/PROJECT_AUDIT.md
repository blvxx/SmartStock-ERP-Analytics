# SmartStock ERP Analytics — project audit

**Audit date:** 2026-12-20  
**Scope:** README, Python package layout, ETL/storage implementation, migrations, tests and CI workflow. Not a real-world 1C configuration audit.

## Current shape

A synthetic end-to-end ERP analytics pipeline: CSV export contract → Python ETL → quality checks → SQLite/PostgreSQL → analytical marts → Streamlit and Power BI-friendly SQL views. It includes immutable source archives, replay detection, checkpoints, forecast vintages, procurement planning and audit history.

## Strengths

- Clear separation between source entities, derived analytical tables and dashboard.
- Business keys and dialect-native upserts protect repeat loads.
- Alembic migrations preserve versioned schema; dedicated migration regression tests exist.
- Source bytes are archived and hashed before transformations read them.
- SQLite and PostgreSQL are both represented in tests/CI.
- Forecasting uses time-aware backtesting rather than claiming accuracy from a single split.
- Synthetic data and the absence of a live 1C connector are stated clearly.
- Source-batch restore verifies the complete archive and target set before writing, rejects symlinks anywhere in the destination path (including target and parent directories) as well as symlink/non-file targets, uses exclusive creation, and rolls back partial output on failure.
- Failure-injection tests prove that an ETL write failure does not replace accepted source data or derived marts, and does not advance the prior source checkpoint.
- Product master validation now rejects blank/whitespace-only category and unit values instead of allowing incomplete dimensions into analytics.
- ETL now records per-file schema drift for missing required columns, additive source columns and incompatible observed types. The report is persisted on successful and failed runs and exposed by `smartstock history`.
- Database-level backup/restore is now supported for SQLite and PostgreSQL: online SQLite snapshots are integrity-checked; PostgreSQL custom-format dumps are inspected with `pg_restore --list`; existing targets require explicit replacement approval; local dump artifacts are ignored by Git.
- ETL persists a per-entity row reconciliation for required sources, distinguishing field/value validation rejects from unknown product/warehouse references; the Streamlit methodology page exposes this balance and a shared KPI catalogue.
- Optional procurement inputs are validated per row: supplier terms and open PO lines produce separate source/accepted/rejected balances and reason-code counts. Valid rows continue to planning; optional counts never inflate the four-entity core balance, and snapshots store no cell values.
- Additive columns remain in the immutable raw archive but are projected out before writes to versioned analytical tables; drift metadata contains no cell values.

## Gaps and risks

1. **1C is still a contract/template:** query snippets need validation against a named configuration (УТ/УНФ/ERP), metadata and actual export semantics.
2. **Checkpoint and data commits are separate:** the documented design is safe-replay rather than exactly-once. Keep this explicit and continue testing crash/replay behavior.
3. **Archive scalability:** BLOB storage in the application database is portfolio-scale; retention, external object storage and access control are production gaps.
4. **Source semantics:** late-arriving corrections, deletes and overlapping incremental windows still need a configuration-specific source adapter.
5. **Operations:** backup/restore drills are implemented and exercised in CI; encrypted off-site retention, PostgreSQL WAL/PITR, monitoring and production access controls remain out of scope.
6. **Operational evidence:** no production 1C host, scheduled refresh or managed backup schedule is claimed.

## Completed in the current maintenance pass

- Atomic, rollback-safe source-batch restore with whole-batch preflight and safe destination handling.
- CLI restore integration test verifies exact bytes in a batch-specific directory.
- Failure-injection ETL test verifies source rows/marts roll back and checkpoints remain unchanged.
- Python CI covers database integration and ETL smoke workflows; the updated workflow adds isolated SQLite and PostgreSQL backup/restore drills. Reconciliation has deterministic unit and ETL integration coverage.
- Added repository-specific agent instructions and a staged roadmap.

## Next focus

Add reconciliation against a named 1C standard report and select one configuration-specific source contract (УТ, УНФ or ERP). The dashboard balance remains an internal ETL consistency check, not an external 1C reconciliation. Optional procurement row validation is now complete for the synthetic export contract.
