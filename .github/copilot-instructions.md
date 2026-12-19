# Copilot Instructions — SmartStock ERP Analytics

Read AGENTS.md, README.md, docs/architecture.md, docs/data_dictionary.md, the 1C integration contract, the relevant migration and tests before editing.

## Non-negotiable contracts
- This is a reproducible synthetic ERP analytics demo, not a live 1C connector. Never imply production integration without a tested configuration-specific adapter.
- Keep source batch identity, canonical manifest SHA-256, immutable raw archive and replay semantics intact.
- Preserve idempotent upserts, business keys, transactional source-load + derived refresh and monotonic timezone-aware UTC checkpoints.
- Failed loads must not advance checkpoints. A replay must not duplicate archived data or facts.
- Keep returns signed for finance while excluding them from gross demand/replenishment where the domain contract requires it.
- Schema changes require Alembic migration, upgrade/downgrade review and SQLite/PostgreSQL tests.
- Use only synthetic company, invoice, product and financial records. Never add real 1C exports or credentials.
- Parameterize SQL values and allow-list identifiers.

## Verification
Run the exact commands in README.md and the relevant .github/workflows/ job. Add deterministic tests for positive, negative, boundary, replay and failure paths. Update the data dictionary, architecture and methodology when public data contracts change.
