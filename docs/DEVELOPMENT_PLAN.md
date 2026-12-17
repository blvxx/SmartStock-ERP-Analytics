# SmartStock ERP Analytics — development plan

**Plan date:** 2026-12-17  
**Product boundary:** synthetic portfolio pipeline. Keep production integrations explicitly out of scope until there is a real configuration, data contract and test environment.

## P0 — recovery and integrity

- [ ] Review and merge the atomic source-batch restore change only after its CI passes (current PR #1).
- [ ] Add failure-injection tests for archive corruption, partial restore, database interruption and retry.
- [ ] Add an end-to-end CLI restore test, including hash verification and refusal to overwrite.
- [ ] Document database backup/restore drills for SQLite and PostgreSQL separately.
- [ ] Add a test proving a failed ETL run cannot advance a source checkpoint or replace the accepted analytical state.

## P1 — make the pipeline easier to operate

- [ ] Add a single documented bootstrap command/script for fresh environments.
- [ ] Add an ETL run summary with source batch, checkpoint, counts, rejects and duration.
- [ ] Add schema-drift reporting that distinguishes missing required fields, optional additions and type changes.
- [ ] Add a reconciliation page/table that explains accepted/rejected rows and all KPI formulas.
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
