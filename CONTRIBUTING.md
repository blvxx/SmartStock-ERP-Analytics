# Contributing

SmartStock ERP Analytics is a reproducible engineering demo built around synthetic 1C-style exports. Contributions should preserve data lineage, transactional ETL behavior and the distinction between example 1C queries and a live integration.

## Development setup

Python 3.10 or newer is required. PostgreSQL is optional for local development; SQLite is the default.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
python -m smartstock.cli migrate
python -m smartstock.cli generate
```

## Validation

Run the local test suite and a deterministic ETL smoke test:

```bash
pytest -q
python -m smartstock.cli run
```

The GitHub Actions workflow additionally applies migrations, runs the test suite and exercises SQLite and PostgreSQL ETL paths. When changing schema or database behavior, add coverage for both engines where practical.

## Engineering rules

- Use synthetic fixtures; never commit production ERP exports or personal/company data.
- Preserve source provenance, stable business keys, idempotency and transactional rollback.
- Keep source watermarks timezone-aware and monotonic; do not advance a checkpoint after a failed load.
- Treat archived source payloads as immutable. Any restore or replay path must preserve checksum verification and avoid overwriting unrelated files.
- Keep return handling explicit and consistent across financial metrics, demand forecasting and replenishment.
- Document assumptions in data contracts and distinguish heuristics from accounting or procurement facts.
- Treat 1C BSL snippets as configuration-specific templates, not a universal drop-in connector.

## Pull request checklist

- [ ] The change includes reproducible tests and a clear explanation.
- [ ] SQLite behavior is covered; PostgreSQL behavior is covered when affected.
- [ ] Migrations and rollback behavior are considered.
- [ ] README and relevant data-contract / architecture documents are updated.
- [ ] No credentials, real ERP exports, database dumps or private identifiers are included.
