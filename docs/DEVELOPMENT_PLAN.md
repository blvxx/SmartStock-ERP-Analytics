# SmartStock ERP Analytics — development plan

**Plan date:** 2026-12-20  
**Product boundary:** synthetic portfolio pipeline. Keep production integrations explicitly out of scope until there is a real configuration, data contract and test environment.

## P0 — recovery and integrity

<badge>Completed in maintenance pass</badge>

- [x] Make source-batch restore preflight the complete archive and all destination conflicts before writing.
- [x] Reject symbolic links in the full restore destination path, including the target directory and parent components; reject symlink/non-file file targets, create files exclusively and roll back files created by a failed restore.
- [x] Add failure-injection tests for partial restore and corrupted archive payloads.
- [x] Add an end-to-end CLI restore test that verifies exact restored bytes and batch-specific output.
- [x] Reject product rows with blank category or unit attributes and cover whitespace-only values in ETL regression tests.
- [x] Add a failure-injection test proving a failed ETL write rolls back accepted source rows and derived marts.
- [x] Verify that the failed ETL run remains auditable and the accepted source checkpoint does not advance.
- [x] Add SQLite online backups with integrity checks and PostgreSQL custom-format archives verified by `pg_restore --list`; require `--replace-existing` for database restore and exercise isolated restore drills for both engines in CI.

## P1 — make the pipeline easier to operate

- [ ] Add a single documented bootstrap command/script for fresh environments.
- [x] Add a bounded ETL run summary CLI with source batch/replay metadata, checkpoint state, row-quality counts, output counts, errors and duration.
- [x] Add schema-drift reporting for missing required fields, additive unconsumed columns and incompatible types; persist it on successful and failed ETL runs and expose it in history.
- [x] Add a persisted per-entity ETL row balance and Streamlit reconciliation/KPI methodology page; keep optional procurement inputs outside the core balance.
- [x] Validate supplier terms and open purchase-order lines row by row; continue planning with valid rows and persist per-file accepted/rejected counts by reason without storing cell values in reconciliation snapshots.
- [ ] Add small, representative fixture datasets to test empty, malformed and high-volume boundaries.

## P2 — source integration contract

- [ ] Select one target 1C configuration and record its metadata names and query assumptions.
- [ ] Implement a read-only extractor with stable upper bound, overlap window and late-arrival handling.
- [ ] Define update/delete semantics and source document identity before incremental ingestion.
- [ ] Add reconciliation against a named 1C standard report; do not claim equivalence before it passes.
- [ ] Keep credentials and production exports outside Git.

## P3 — scale and operations

- [ ] Define archive retention, compression and external object-storage interface.
- [ ] Add least-privilege database roles and documented secrets handling.
- [ ] Add structured logs, ETL freshness checks and actionable failure alerts.
- [ ] Test migration upgrade/downgrade and restore on realistic data volumes.
- [ ] Publish a reproducible Docker/demo workflow without confusing it with production deployment.

## Definition of done

Every data-contract change has a migration, data-dictionary update, deterministic fixture, negative/replay test, SQLite/PostgreSQL CI evidence and a documented recovery path.
