# AGENTS.md — SmartStock ERP Analytics

Read this guide before editing code. The repository is a synthetic ERP/data-engineering case study, not a live 1C integration.

## First reads

1. `README.md` — setup, CLI, architecture and demonstrated capabilities.
2. `docs/architecture.md` — transaction boundaries and production gaps.
3. `docs/data_dictionary.md` — canonical columns and meanings.
4. `docs/1c_integration_contract.md` and relevant query templates under `1c/`.
5. Relevant migration under `migrations/versions/` and tests under `tests/`.
6. `CONTRIBUTING.md` and `SECURITY.md`.

## Architecture

- Python package: `src/smartstock/`.
- ETL: `etl.py`; data-quality rules: `data_quality.py`.
- Persistence, migrations, source archive, batches, checkpoints, per-run reconciliation snapshots and idempotent upserts: `storage.py`, Alembic `migrations/`.
- Per-entity count balance: `reconciliation.py`; shared dashboard KPI definitions: `kpi_catalog.py`.
- Database-level backup/restore and format verification: `database_backup.py`; operator commands live in `cli.py`.
- Analytics: inventory, inventory economics/priority, procurement, segmentation, forecasting and historical analytics modules.
- Dashboard: root `app.py` (Streamlit); SQL/BI contracts: `sql/` and `docs/power_bi_star_schema.md`.

## Local commands

Use Python 3.10+ and a virtual environment.

```bash
python -m pip install -r requirements.txt
python -m pip install -e .
python -m pip install -e ".[dev]"
smartstock --help
smartstock migrate
smartstock generate
smartstock run
streamlit run app.py
pytest -q
```

For PostgreSQL, set `DATABASE_URL` using `.env.example`; never commit credentials. SQLite is the local default. CI runs database-backed tests and ETL smoke workflows; consult `.github/workflows/tests.yml` for the exact service setup.

## Non-negotiable data contracts

- Demo company, sales, product and financial records are synthetic. Do not add real 1C exports, taxpayer IDs or customer data.
- Preserve business keys and idempotent upserts. Repeated source deliveries must not silently duplicate facts.
- Raw archive content is immutable and SHA-256 verified. Source-batch restore must not overwrite user files or follow symlinks.
- Database backup must be verified before publication, must never overwrite an existing backup file, and database restore must require explicit confirmation before replacing an existing target. PostgreSQL uses `pg_dump`/`pg_restore`; SQLite uses the online backup API.
- Watermarks are timezone-aware, normalized to UTC and monotonic. Failed loads must not advance the checkpoint.
- Source load + derived refresh is transactional; batch registration/audit and checkpoint commits are separate by design. Document replay/recovery behavior.
- Returns remain signed for financial reporting but are excluded from gross demand forecasting/replenishment where the domain contract says so.
- Any schema change needs an Alembic migration, upgrade/downgrade review, and SQLite/PostgreSQL tests.
- A 1C query template is not proof of a working connector. Do not claim a live adapter without a tested configuration-specific integration.

## Working rules

- Add deterministic tests for positive, negative, boundary, replay and failure paths.
- Avoid changing both source schema and business semantics in one unreviewable patch.
- Keep SQL identifiers allow-listed; parameterize values.
- Preserve provenance and explain the meaning/limits of every KPI. Keep the four-entity row balance separate from optional procurement inputs unless row-level rejects are captured for them.
- Update data dictionary, architecture and README whenever a public data contract changes. If reconciliation logic changes, update deterministic balance tests and the KPI/methodology page.
- Never claim production readiness, forecast accuracy, live ERP access or BI deployment without evidence.
