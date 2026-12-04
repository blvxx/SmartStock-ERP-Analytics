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
- `quality_rejects`: source rows rejected with explicit reason codes.

Derived tables are transactionally refreshed during each ETL load; their Alembic-managed DDL and indexes remain intact. They should not be treated as manually maintained source data.

## Source validation and reject reporting

All four source files are validated before analytical calculations. Duplicate product, warehouse and inventory business keys are rejected; inventory quantities and costs must be finite and non-negative. Sales and returns must follow the signed-operation convention above. Unknown product or warehouse references are rejected. The `quality_rejects` table includes `source_table` and `reject_reason` so issues can be traced to the original extract.

## ETL audit table

`etl_runs` stores a unique run ID, status, UTC start/end timestamps, source batch ID, replay flag, source file manifest (name, byte size and SHA-256), accepted/rejected row counts, product count, replenishment/forecast row counts and a bounded error message. It records failed runs as well as successful runs. Exact source bytes are archived separately in `source_batch_files`, keyed by batch ID and filename.

## Privacy

Never put real customer, supplier, employee, contract, document or tax identifiers into public demo data. Hashing alone is not anonymization if records can be re-identified.
