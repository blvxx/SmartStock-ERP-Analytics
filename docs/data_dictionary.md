# Data dictionary

All identifiers and values are synthetic. CSV files are the portable integration contract between the 1C export and Python pipeline.

## sales.csv
- source_document_id: synthetic source document key.
- source_line_number: line number within source document; together they form the idempotency key.
- date: operation date, ISO-8601.
- product_id / warehouse_id: synthetic dimension keys.
- quantity: positive for SALE, negative for RETURN.
- revenue / cost: signed RUB amounts; returns are negative.
- operation_type: SALE or RETURN.

## products.csv
product_id, product_name, category, unit, unit_cost, lead_time_days.

## warehouses.csv
warehouse_id, warehouse_name.

## inventory.csv
snapshot_date, product_id, warehouse_id, stock_quantity, unit_cost.

## Privacy
Never put real customer, supplier, employee, contract, document or tax identifiers into public demo data. Hashing alone is not anonymization if records can be re-identified.
