# SmartStock ERP Analytics

**Advanced portfolio project: 1C ERP → Python ETL → SQL → inventory analytics → Streamlit**

SmartStock is a reproducible, end-to-end demonstration of an ERP analytics workflow for the fictional company **ООО «Ромашка»**. It includes synthetic source data, data-quality controls, sales and inventory metrics, ABC/XYZ segmentation, replenishment recommendations, SQLite/PostgreSQL persistence, a Streamlit dashboard, example 1C (BSL) extracts, and automated tests.

> All company, product, warehouse, document and financial data in this repository are synthetic. No real taxpayer IDs or production ERP exports are used. The 1C snippets are adaptation templates: metadata names vary by configuration and must be checked in the target infobase.

## Quick start

Python 3.10+ is recommended.

```bash
git clone https://github.com/blvxx/SmartStock-ERP-Analytics.git
cd SmartStock-ERP-Analytics
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
python -m smartstock.cli generate
python -m smartstock.cli run
streamlit run app.py
```

By default, the project stores data in a local SQLite database at `data/smartstock.db`. To use PostgreSQL, set `DATABASE_URL` (see `.env.example`) and run the same pipeline. SQLite and PostgreSQL are both supported through SQLAlchemy.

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
             ├── ABC revenue segmentation
             ├── XYZ demand variability
             └── reorder point / suggested order
             │
             ▼
   SQLAlchemy storage (SQLite / PostgreSQL)
             │
       ┌─────┴─────────┐
       ▼               ▼
 Streamlit UI      SQL marts / Excel / BI
       │
       ▼
 KPIs, stock risks, ABC-XYZ, purchase actions
```

## Features

- Deterministic synthetic data generation (fixed random seed).
- ETL with required-column checks, type conversion, duplicate handling and reject reporting.
- Explicit treatment of returns: negative sales rows are retained and classified, not silently discarded.
- Data-quality checks for missing keys, invalid quantities/amounts, unknown product/warehouse references and duplicate source keys.
- Revenue, COGS, gross profit and gross margin.
- ABC classification by cumulative revenue share and XYZ classification by monthly demand coefficient of variation.
- Inventory snapshots, average inventory, turnover and days inventory outstanding (DIO).
- Reorder point and suggested replenishment quantity using configurable lead time and service-level z-score.
- SQLite by default; PostgreSQL via `DATABASE_URL`.
- Streamlit dashboard with period and warehouse filters.
- BSL query templates and SKD implementation guide.
- Pytest unit/integration tests and GitHub Actions CI.

## Repository layout

```text
.
├── app.py
├── src/smartstock/
│   ├── config.py
│   ├── demo_data.py
│   ├── data_quality.py
│   ├── metrics.py
│   ├── segmentation.py
│   ├── inventory.py
│   ├── storage.py
│   ├── etl.py
│   └── cli.py
├── data/raw/                 # generated CSV files; not committed
├── sql/schema.sql
├── sql/marts.sql
├── 1c/queries/               # BSL query templates
├── docs/                     # architecture, dictionary, SKD guide
├── tests/
└── .github/workflows/tests.yml
```

## Main calculations

- **Gross profit** = revenue − cost of goods sold.
- **Gross margin** = gross profit / revenue (undefined when revenue is zero; stored as 0 for display).
- **ABC**: products are ranked by positive net revenue; configurable cumulative thresholds default to 80% / 95%.
- **XYZ**: population coefficient of variation of monthly demand; defaults X ≤ 0.10, Y ≤ 0.25, otherwise Z. Zero-sales months are included.
- **Average inventory**: average of available daily/month-end snapshots in the selected period; the dashboard labels the snapshot basis.
- **DIO** = average inventory value / COGS × days in period. Not calculated when COGS is zero.
- **Reorder point** = average daily demand × lead time + safety stock.
- **Safety stock** = z × daily demand standard deviation × √lead time. This is a simplified independent-demand model; real lead-time variability and seasonality require a richer model.

All monetary values are in fictional RUB. Thresholds and service levels are demo assumptions, not procurement advice.

## Run commands

```bash
# Generate reproducible synthetic CSV files
python -m smartstock.cli generate

# Run ETL and load the configured database
python -m smartstock.cli run

# Run tests
pytest -q

# Start dashboard
streamlit run app.py
```

## PostgreSQL

Create a database, then set for example:

```bash
DATABASE_URL=postgresql+psycopg://smartstock:change_me@localhost:5432/smartstock
```

The pipeline creates its tables via SQLAlchemy. For a managed deployment, use migrations (e.g. Alembic), a dedicated least-privilege database role, secrets management and backups. Never commit credentials.

## 1C integration boundary

The `1c/queries` folder contains BSL query examples for sales and stock balances. The exact document/register names and fields depend on the 1C configuration (УТ, УНФ, ERP, custom configuration). Validate metadata in the Configurator/Query Console. The demo can run without an installed 1C instance by using the synthetic CSV contract documented in `docs/data_dictionary.md`.

## Data privacy

- Fictional organization: ООО «Ромашка».
- No real company names, personal data, real INNs, addresses, phone numbers or production identifiers.
- Do not upload real ERP exports to a public repository.
- The example INN is intentionally omitted: do not use a plausible-looking identifier as a real tax number.

## Known limitations / next steps

1. Replace example metadata references with the actual target 1C configuration and verify totals against standard reports.
2. Add incremental extraction with a watermark and idempotent upsert keyed by source document + line.
3. Add Alembic migrations and structured ETL run metadata.
4. Add backtesting for reorder policies and forecast evaluation (MAE, RMSE, WAPE).
5. Add Power BI model and report file once a compatible authoring environment is available.
6. Add integration tests against a disposable PostgreSQL service in CI.

## Disclaimer

This is an educational portfolio project and a simplified analytical model. It is not a certified 1C integration, statutory accounting system, or production procurement optimizer.
