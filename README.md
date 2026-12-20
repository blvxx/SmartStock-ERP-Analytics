# SmartStock ERP Analytics

**Engineering demo: 1C-style export → Python ETL → SQL → demand & inventory analytics → Streamlit**

SmartStock is a reproducible, end-to-end demonstration of an ERP analytics workflow for the fictional company **ООО «Ромашка»**. It includes synthetic source data, data-quality controls, sales and inventory metrics, ABC/XYZ segmentation, replenishment recommendations, demand forecasting with rolling backtesting, SQLite/PostgreSQL persistence, a Streamlit dashboard, example 1C (BSL) extracts, and automated tests.

[![Python CI](https://github.com/blvxx/SmartStock-ERP-Analytics/actions/workflows/tests.yml/badge.svg)](https://github.com/blvxx/SmartStock-ERP-Analytics/actions/workflows/tests.yml) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

<!-- PROFILE_CARD_START -->
<!-- Approved original 400x400 visual card. Add at assets/profile-card.webp without cropping or resizing. -->
<!-- PROFILE_CARD_END -->

> Explore the [SmartStock engineering case study](https://blvxx.github.io/portfolio/case-studies.html#smartstock) for architecture, data-integrity decisions, implementation links and current limitations.

> All company, product, warehouse, document and financial data in this repository are synthetic. No real taxpayer IDs or production ERP exports are used. The 1C snippets are adaptation templates: metadata names vary by configuration and must be checked in the target infobase.

## Quick start

Python 3.10 or newer is required.

```bash
git clone https://github.com/blvxx/SmartStock-ERP-Analytics.git
cd SmartStock-ERP-Analytics
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
smartstock migrate
smartstock generate
smartstock run
streamlit run app.py
# Restore an archived source package by its batch ID:
python -m smartstock.cli restore --batch-id YOUR_BATCH_UUID
# Inspect recent ETL runs, batches, checkpoints, rejects and duration:
smartstock history --limit 20
# Inspect one run or one source:
smartstock history --run-id YOUR_ETL_RUN_UUID
smartstock history --source 1c_ut
# Create a verified database backup at a new path:
smartstock db-backup --output backups/smartstock.sqlite.backup
# Restore the configured database only with explicit replacement approval:
smartstock db-restore --backup backups/smartstock.sqlite.backup --replace-existing
# Record the source cursor covered by this completed export:
python -m smartstock.cli run --source-name 1c_ut --watermark 2026-12-04T20:00:00Z
```

By default, the project stores data in a local SQLite database at `data/smartstock.db`. To use PostgreSQL, set `DATABASE_URL` (see `.env.example`) and run the same pipeline. Both engines are accessed through SQLAlchemy.

## Architecture map

![SmartStock analytics pipeline](./docs/analytics-pipeline.svg)

The diagram is a high-level view of the current reproducible portfolio pipeline; it does not imply a live 1C connector.

## Architecture

```text
1C:Enterprise (BSL query / scheduled export)
             │ CSV UTF-8 (synthetic demo supported)
             ▼
      data/raw/*.csv
             │
             ▼
 Python ETL: schema checks → cleaning → quality report
             │
             ├── sales / inventory / product dimensions
             ├── gross profit, margin, turnover, DIO
             ├── ABC / XYZ segmentation
             ├── reorder point / suggested order
             └── daily demand → rolling backtest → 14-day forecast
             │
             ▼
   SQLAlchemy storage (SQLite / PostgreSQL)
             │
       ┌─────┴─────────┐
       ▼               ▼
 Streamlit UI      SQL marts / BI
```

## Features

- Deterministic synthetic ERP extracts (fixed random seed).
- ETL with required-column and non-empty product-attribute checks, finite numeric validation, source-key validation, signed operation rules, reference integrity and reject reporting.
- Idempotent source loads using database-enforced business keys and native SQLite/PostgreSQL upserts; repeat deliveries update existing rows.
- Content-addressed source batch registry: canonical manifest SHA-256, stable batch ID, first/last-seen timestamps and delivery count.
- Immutable raw source archive: exact CSV bytes are stored once per batch/file with SHA-256 and size metadata; ETL verifies the file has not changed between manifest calculation and archival. Archived payloads can be read back or restored by batch ID for reproducible investigation and reprocessing.
- Exact replay detection: repeated deliveries of an unchanged set of input files are flagged in ETL history without creating duplicate batch records. Replays do not duplicate archived payloads.
- Monotonic source checkpoints: an optional timezone-aware ISO-8601 watermark is recorded only after the data load succeeds; the checkpoint cannot move backwards, and failed loads do not advance it. Each source (for example, a named 1C export) has an independent cursor.
- ETL run audit log with start/end status, row-count metrics, source file sizes and SHA-256 checksums, captured failure messages, and privacy-safe source schema drift summaries (missing required columns, additive columns and incompatible types).
- Per-entity ETL reconciliation snapshot for sales, products, warehouses and inventory: source, accepted, validation-rejected, reference-rejected and unaccounted row counts are persisted for each run.
- Optional procurement row-quality reporting: supplier terms and open PO lines are validated independently; valid rows continue to planning, rejected rows are counted by reason code in a separate per-file balance, and the four-entity core totals remain unchanged.
- Transactional load batches: source upserts and derived mart rebuilds commit or roll back together.
- Explicit treatment of returns: negative sales rows are retained for financial analysis, but returns are excluded from gross demand forecasting, replenishment demand and XYZ demand-variability calculations.
- Data-quality checks across sales, returns, product/warehouse masters and stock snapshots: missing keys, invalid/non-finite values, signed-operation rules, duplicate business keys and unknown references.
- Revenue, COGS, gross profit and gross margin.
- ABC classification by cumulative revenue share and XYZ classification by monthly demand coefficient of variation.
- Inventory snapshots, average inventory, turnover and days inventory outstanding (DIO).
- Inventory economics mart: stock working capital at cost, days of cover, excess stock above a 30-day demand target, shortage value, annualized holding-cost estimate and seven-day gross-margin exposure proxy.
- SKU-level priority mart: independent ABC classes by revenue and gross profit, XYZ demand variability and inventory exposure combined into transparent P1–P4 planner review queues.
- Reorder point and suggested replenishment quantity using configurable lead time and service-level z-score.
- Procurement planning mart: supplier selection by unit cost/lead time, supplier-specific lead-time recalculation, open-order inbound deduction, overdue inbound visibility, MOQ and pack-multiple rounding, P1–P4 budget allocation, and explicit budget/missing-terms blocks.
- Procurement stress scenarios: baseline, demand +20%, lead time +25%, purchase price +10%, and combined stress, each compared with unconstrained demand and a user-defined budget.
- Demand forecasting baselines: last observation, 7-day moving average, 7-day seasonal naive, Croston and Syntetos-Boylan Approximation (SBA) for intermittent demand.
- Expanding-window time-series backtesting with MAE, RMSE and WAPE; forecasts are selected per product by lowest validation WAPE.
- 14-day daily forecast and model comparison in Streamlit.
- SQLite by default; PostgreSQL via `DATABASE_URL`, with SQLite/PostgreSQL upsert, audit, migration and full ETL smoke tests in GitHub Actions.
- Alembic-managed source and analytical schemas with workload-oriented indexes; derived refreshes preserve table DDL and replace rows transactionally.
- Historical analytics snapshots for replenishment, procurement decisions, inventory priority and ABC/XYZ classification; immutable forecast vintages by ETL run with realized accuracy by horizon; same-date reruns are idempotent and later snapshot dates preserve prior planning states. Forecast-vs-actual view aggregates gross SALE demand and excludes returns. See [historical analytics](docs/historical_analytics.md).
- Power BI semantic views plus a conformed star-schema layer: `vw_dim_product`, `vw_dim_warehouse`, `vw_dim_supplier`, `vw_dim_date` and `vw_star_fact_*` views expose stable dimension keys and explicit fact grains. See [Power BI star schema](docs/power_bi_star_schema.md) for relationships, measures and refresh guidance.
- CLI recovery: restore an archived source batch with `python -m smartstock.cli restore --batch-id <BATCH_UUID>`; the full batch is verified before writes, symbolic-link destinations are rejected, conflicting files are never overwritten, and newly created files are rolled back if a restore write fails.
- Database recovery: `smartstock db-backup --output <NEW_FILE>` creates a verified SQLite snapshot or PostgreSQL custom-format dump without overwriting an existing file; `smartstock db-restore --backup <FILE>` verifies the archive and requires `--replace-existing` before modifying an existing database. See [database backup and restore runbook](docs/database_backup_restore.md).
- Reconciliation and KPI methodology page in Streamlit: the latest persisted row balance by entity and a shared catalogue of dashboard formulas, scopes and caveats. See [reconciliation and KPI methodology](docs/reconciliation_and_kpi_methodology.md).
- 1C query templates for sales, returns, products and warehouses, plus a detailed exchange contract and SKD guide.
- Pytest tests, SQLite/PostgreSQL integration coverage and GitHub Actions CI.

The dashboard supports date and warehouse filters for sales KPIs and replenishment risk. The sidebar also exposes **Сверка и методология** with per-entity ETL balance and the KPI formula catalogue. The procurement panel accepts a planning budget and recalculates the compliant purchase proposal without transmitting orders. An expandable what-if section compares demand, lead-time and cost stress scenarios. The SKU priority queue is aggregated across warehouses and filtered to products present in the selected warehouse. Forecasts are currently product-level across all warehouses. The ETL history shows batch IDs and whether an exact source replay was detected. When supplied, the source name and normalized watermark are recorded in ETL history; the source_checkpoints table exposes the latest successful cursor per source.

## Forecasting methodology

Demand is aggregated to a dense daily product series. Calendar gaps are filled with zero demand; customer returns are excluded. Each validation fold trains only on observations strictly earlier than its holdout window (expanding-window backtest). The default evaluation uses 7-day holdouts, 7-day steps and up to six recent folds after a 28-day minimum training period.

- **Naive**: repeat the last observed daily demand.
- **Moving average**: repeat the mean of the last seven days.
- **Seasonal naive**: repeat the previous seven-day pattern.
- **Croston**: smooth non-zero demand sizes and the intervals between non-zero events; use for intermittent demand.
- **SBA**: Croston rate with the standard `(1 - alpha/2)` bias adjustment.
- **MAE**: mean absolute error in units.
- **RMSE**: root mean squared error in units; penalizes larger misses.
- **WAPE**: total absolute error divided by total actual demand. It is undefined when the holdout contains no demand.

The lowest-WAPE model is selected independently per product, with Croston/SBA considered alongside dense-series baselines. This is a transparent baseline set, not a sophisticated seasonal or causal forecasting model. Intermittent-demand methods are most useful for sparse series and still require enough non-zero observations for meaningful validation. Forecast quality depends on history length and demand pattern; no future data is used during validation.

## Main calculations

- **Gross profit** = revenue − cost of goods sold.
- **Gross margin** = gross profit / revenue.
- **XYZ**: population coefficient of variation of monthly demand; zero-sales months are included.
- **DIO** = average inventory value / COGS × days in period.
- **Reorder point** = average daily demand × lead time + safety stock.
- **Safety stock** = z × daily demand standard deviation × √lead time.
- **Excess stock value** = max(0, on-hand units − target coverage units) × unit cost.
- **Shortage value** = max(0, target coverage units − on-hand units) × unit cost.
- **Annual holding-cost estimate** = current inventory value × assumed annual holding-cost rate (25% by default).
- **Stockout exposure proxy** = recent average daily gross margin × 7 days when stock is below the 30-day target. This is an at-risk estimate, not booked lost sales.

All monetary values are in fictional RUB. Thresholds and service levels are demo assumptions, not procurement advice. The [full KPI catalogue](docs/reconciliation_and_kpi_methodology.md) lists calculation scopes and caveats for the dashboard's derived measures.

## PostgreSQL

Create a database, install PostgreSQL client tools (`pg_dump` and `pg_restore`) on the machine running the CLI, then set for example:

```bash
DATABASE_URL=postgresql+psycopg://smartstock:change_me@localhost:5432/smartstock
```

Run `python -m smartstock.cli migrate` to apply Alembic migrations. Alembic versions the ETL audit, source batch archive, typed source entities, analytical marts, source checkpoints and inventory economics mart. For a managed deployment, use a dedicated least-privilege database role, secrets management and backups. Never commit credentials.

## 1C integration boundary

Optional `supplier_terms.csv` and `open_purchase_orders.csv` extend the four required ERP extracts with procurement conditions and open inbound orders. See `docs/procurement_planning.md` for the data contract. The demo generator creates fictional examples.

The `1c/queries` folder contains BSL query examples for sales and stock balances. The exact document/register names and fields depend on the 1C configuration (УТ, УНФ, ERP, custom configuration). Validate metadata in the Configurator/Query Console. The demo runs without an installed 1C instance by using the synthetic CSV contract documented in `docs/data_dictionary.md`.

## Data privacy

- Fictional organization: ООО «Ромашка».
- No real company names, personal data, real INNs, addresses, phone numbers or production identifiers.
- Do not upload real ERP exports to a public repository.

## Known limitations / next steps

1. Replace example metadata references with the actual target 1C configuration and verify totals against standard reports.
2. Connect a configuration-specific 1C extractor that reads from the previous checkpoint minus an overlap window through a captured upper bound, emits a complete manifest, and advances the cursor only after successful load. The current CLI records a cursor for a delivered extract; it does not itself query 1C or filter source rows incrementally.
3. Define encrypted off-site backup retention, PostgreSQL WAL/PITR, monitoring and operational access controls before using real business data.
4. Add configurable archive retention, external object storage for large extracts, and access controls before production use.
5. Improve forecasting with intermittent-demand methods, seasonality diagnostics and prediction intervals.
6. Add contract tests and reconciliation against a real 1C configuration.
7. Build and validate a PBIX report on the conformed SQL star-schema views; the database-side model contract is now available.
8. Extend procurement with freight, tax, supplier capacity, credit limits, shelf life and multi-supplier split sourcing; reconcile the model with actual purchasing documents.

## License

No explicit license is currently included in this repository. Public visibility on GitHub does not grant permission to reuse, redistribute or incorporate the code into another product.

## Disclaimer

This is an educational portfolio project and a simplified analytical model. It is not a certified 1C integration, statutory accounting system, or production procurement optimizer.
