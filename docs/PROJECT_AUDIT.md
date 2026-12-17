# SmartStock ERP Analytics — project audit

**Audit date:** 2026-12-17  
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

## Gaps and risks

1. **1C is still a contract/template:** query snippets need validation against a named configuration (УТ/УНФ/ERP), metadata and actual export semantics.
2. **Checkpoint and data commits are separate:** the documented design is safe-replay rather than exactly-once. Keep this explicit and test crash/replay behavior.
3. **Archive scalability:** BLOB storage in the application database is portfolio-scale; retention, external object storage and access control are production gaps.
4. **Source semantics:** schema drift, late-arriving corrections, deletes and overlapping incremental windows need a configuration-specific source adapter.
5. **Restore safety:** current work includes a PR adding batch preflight, exclusive creation, symlink rejection and rollback tests; do not assume it is merged until PR checks and merge are complete.
6. **Operational evidence:** no production 1C host, scheduled refresh or managed backup schedule is claimed.

## Next focus

Harden restore/recovery and make the source contract executable; then move toward a repeatable, operator-friendly ingestion and reconciliation workflow.
