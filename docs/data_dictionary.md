# Data dictionary

All identifiers and values are synthetic. CSV files are the portable integration contract between the 1C export and Python pipeline.

## sales.csv

| Column | Meaning | Validation / semantics |
|---|---|---|
| source_document_id | Source document identifier | Required, non-empty |
| source_line_number | Line number inside document | Required positive integer |
| date | Operation date | ISO-8601 |
| product_id / warehouse_id | Dimension keys | Required; checked against exported dimensions |
| quantity | Signed quantity | Positive for SALE, negative for RETURN |
| revenue / cost | Signed RUB amounts | SALE amounts non-negative; RETURN amounts non-positive |
| operation_type | SALE or RETURN | Required enum |

**Business key:** `(source_document_id, source_line_number)`. It is enforced by a unique database index and used for idempotent upsert. If the same source line is re-exported with corrected values, the stored row is updated rather than duplicated.

## products.csv

`product_id, product_name, category, unit, unit_cost, lead_time_days`.

All six fields are required; `product_id`, `product_name`, `category` and `unit` must be non-empty after trimming whitespace. Numeric fields must be finite, and `unit_cost` / `lead_time_days` must satisfy the ETL validation rules.

**Business key:** `product_id`. Re-import updates changed attributes. Absence from a later extract does not currently delete a previously loaded product.

## warehouses.csv

`warehouse_id, warehouse_name`.

**Business key:** `warehouse_id`.

## inventory.csv

`snapshot_date, product_id, warehouse_id, stock_quantity, unit_cost`.

**Business key:** `(snapshot_date, product_id, warehouse_id)`. A corrected snapshot row updates the existing record.

## Derived database tables

- `abc_xyz`: product revenue/demand segmentation.
- `replenishment`: stock-risk and order-quantity suggestions.
- `demand_forecasts`: daily per-product forecasts and selected baseline model.
- `forecast_evaluation`: rolling holdout metrics (MAE, RMSE, WAPE).
- `inventory_economics`: latest product/warehouse stock valuation, 30-day demand coverage, excess/shortage value and estimated carrying-cost/stockout exposure.
- `quality_rejects`: source rows rejected with explicit reason codes.

Derived tables are transactionally refreshed during each ETL load; their Alembic-managed DDL and indexes remain intact. They should not be treated as manually maintained source data.

## Source validation and reject reporting

All four source files are validated before analytical calculations. Duplicate product, warehouse and inventory business keys are rejected; inventory quantities and costs must be finite and non-negative. Sales and returns must follow the signed-operation convention above. Unknown product or warehouse references are rejected. The `quality_rejects` table includes `source_table` and `reject_reason` so issues can be traced to the original extract.

## ETL audit table

`etl_runs` stores a unique run ID, status, UTC start/end timestamps, source batch ID, replay flag, source file manifest (name, byte size and SHA-256), legacy sales-only source/accepted counts, aggregate rejected row count, product count, replenishment/forecast row counts, a bounded error message, a nullable `schema_drift` JSON document, and a nullable per-entity `reconciliation` JSON snapshot (revision `20261218_0017`). It records failed runs as well as successful runs. Exact source bytes are archived separately in `source_batch_files`, keyed by batch ID and filename.

The `schema_drift` object carries a contract version, per-file status and three categories: missing required columns, additive columns not consumed by the current ETL contract, and incompatible observed types for known columns. It stores column names/type labels only; it never stores cell values or sample identifiers. Additive columns remain recoverable in the immutable source archive and are projected out before writes to fixed analytical tables. Missing required columns and incompatible types are recorded even when validation fails the run. `smartstock history` exposes this summary without changing pipeline state.


## ETL row reconciliation

The `etl_runs.reconciliation` JSON snapshot records row counts separately for the four required source entities: sales, products, warehouses and inventory. Each entity distinguishes validation rejects from reference rejects (unknown product/warehouse links). The balance is `source_rows = accepted_rows + rejected_rows`; `unaccounted_rows` remains visible and the balance is marked failed if any entity does not reconcile.

Optional procurement inputs are validated row by row but reported in separate per-file balances, never added to the four-entity totals. `supplier_terms.csv` checks non-empty supplier/product keys, finite non-negative MOQ/cost/lead-time values, a positive integer pack multiple, explicit active flags and duplicate supplier/product keys. `open_purchase_orders.csv` checks order/supplier/product/warehouse keys, positive integer line numbers, finite non-negative ordered/received quantities, received quantity not exceeding ordered quantity, a valid expected receipt date, known order status and duplicate order-line keys. Valid rows continue to planning when other rows are rejected. The reconciliation snapshot stores accepted/rejected counts and counts by reason code; reason counts can overlap when one row has multiple violations. Source cell values remain only in the immutable batch archive. See [ETL reconciliation and KPI methodology](reconciliation_and_kpi_methodology.md).


## Privacy

Never put real customer, supplier, employee, contract, document or tax identifiers into public demo data. Hashing alone is not anonymization if records can be re-identified.

## Inventory economics mart

`inventory_economics` is rebuilt from the latest stock snapshot per product and warehouse plus the most recent 30 calendar days of gross SALE demand.

| Field | Meaning |
|---|---|
| inventory_value | Current units × unit cost |
| avg_daily_demand | Gross SALE quantity / 30 calendar days |
| days_of_cover | Current stock / average daily demand; null when demand is zero |
| target_stock_units | Average daily demand × 30 days |
| excess_stock_value | Units above target × unit cost |
| shortage_value | Units below target × unit cost |
| annual_holding_cost_estimate | Inventory value × assumed 25% annual carrying-cost rate |
| stockout_exposure_value | Seven-day recent gross-margin proxy when stock is below target |

These are management estimates, not accounting postings. The 25% carrying-cost rate, 30-day target and seven-day exposure horizon are explicit demo assumptions. Stockout exposure is not observed lost revenue: actual lost sales require availability, substitution and unfulfilled-demand data.

## Power BI semantic views

Migration `20261204_0007` publishes read-only views intended as a stable reporting contract:

- `vw_dim_product`: product attributes and default unit cost/lead time.
- `vw_dim_warehouse`: warehouse labels.
- `vw_fact_sales`: sales/returns at source document line grain, enriched with product and warehouse names.
- `vw_fact_inventory`: stock snapshots at product/warehouse/date grain with calculated inventory value.
- `vw_inventory_economics`: latest working-capital, excess/shortage and cost-at-risk measures.

Use the source document line as the sales fact grain and the snapshot/product/warehouse tuple as the inventory fact grain. Do not join sales and inventory facts directly at row level; aggregate each fact to the intended reporting dimensions first to avoid fan-out.


## Procurement source files

### `supplier_terms.csv` (optional)

| Column | Type | Meaning |
|---|---|---|
| supplier_id | string | Supplier master identifier |
| product_id | string | Product/SKU identifier |
| min_order_qty | number | Supplier minimum order quantity in base units |
| pack_multiple | integer | Order quantity must be a multiple of this value |
| unit_cost | number | Supplier unit purchase price in fictional RUB |
| lead_time_days | number | Supplier lead time in calendar days |
| active | boolean | Whether the supplier-product condition is currently selectable |

Multiple active suppliers may be supplied for one product. The planner selects the lowest unit cost, then shortest lead time, then supplier ID.

### `open_purchase_orders.csv` (optional)

| Column | Type | Meaning |
|---|---|---|
| purchase_order_id | string | Purchase order identifier |
| line_number | integer | Purchase order line number |
| supplier_id | string | Supplier identifier |
| product_id | string | Product/SKU identifier |
| warehouse_id | string | Destination warehouse |
| ordered_qty | number | Ordered base units |
| received_qty | number | Already received base units |
| expected_receipt_date | date | Expected receipt date |
| status | string | OPEN, PARTIAL, CLOSED or CANCELLED |

Only OPEN/PARTIAL outstanding quantities due no later than the new supplier's planned arrival date reduce the procurement requirement. Both files are optional; without supplier terms the planner explicitly marks lines as MISSING_TERMS and does not invent a supplier or price.


## Conformed Power BI star schema

Migration `20261205_0010` adds a reporting layer without changing operational table grains:

- `vw_dim_date`: ISO date key plus year, quarter, month, day and year-month attributes for dates currently observed in the facts.
- `vw_dim_supplier`: distinct supplier identifiers from supplier terms and current procurement proposals; descriptive supplier master attributes are not yet part of the source contract.
- `vw_star_fact_sales`: source document line grain.
- `vw_star_fact_inventory`: product/warehouse/snapshot grain.
- `vw_star_fact_replenishment`: current product/warehouse planning row; its snapshot date is descriptive because the mart is rebuilt to current state.
- `vw_star_fact_forecast`: product/forecast-date grain.
- `vw_star_fact_procurement`: current product/warehouse proposal row; its snapshot date is descriptive because the mart is rebuilt to current state.

The product and warehouse dimensions reuse `vw_dim_product` and `vw_dim_warehouse` from migration `20261204_0007`; `vw_dim_supplier` is added in migration `20261205_0011`. All facts expose natural dimension keys and do not join dimensions into their rows. Use one-to-many, single-direction dimension-to-fact relationships in Power BI. Never join fact tables directly: aggregate measures independently to avoid row multiplication.

Replenishment and procurement marts are overwritten with each ETL refresh and therefore do not preserve historical planning snapshots. The date view contains observed dates rather than a continuous calendar. Create a continuous date table in Power BI or Power Query when visuals need dates with no activity. Product and warehouse attributes are current-state values; this model does not implement slowly changing dimensions. See [power_bi_star_schema.md](power_bi_star_schema.md) for detailed relationships and starter DAX measures.
