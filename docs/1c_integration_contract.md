# 1C:Enterprise integration contract

This document defines the boundary between a 1C infobase and SmartStock. The repository contains query examples, not a universal ready-to-run extension: metadata differs between УТ 11, УНФ, ERP 2.x and customized configurations. Validate every register, document tabular section and resource in the target infobase before enabling scheduled exchange.

## Exchange layout

A delivery is a complete, UTF-8 CSV set for the selected extraction window. Query templates for sales, returns, products and warehouses are in `1c/queries`; the exact metadata and cost register must be adapted and reconciled in the target infobase:

- `sales.csv` — posted sales and return lines.
- `products.csv` — product master data.
- `warehouses.csv` — warehouse master data.
- `inventory.csv` — stock snapshot by product, warehouse and snapshot date.

The current ETL records a SHA-256 checksum and byte size for every file. A successful load writes accepted source records using business-key upserts and rebuilds derived analytics in a database transaction.

## Required field mapping

| SmartStock field | 1C source concept | Mapping rule |
|---|---|---|
| source_document_id | Document reference | Export stable reference UUID, not just the human-readable number |
| source_line_number | Tabular section line number | Positive integer; stable within the document |
| date | Document date / operation date | ISO-8601 date; agree on timezone and business-date convention |
| product_id | Номенклатура reference | Stable reference UUID, not description |
| warehouse_id | Склад reference | Stable reference UUID, not warehouse name |
| quantity | Line quantity | SALE positive; RETURN negative |
| revenue | Line amount | SALE non-negative; RETURN non-positive; define VAT and discount treatment |
| cost | Cost of goods sold | Obtain from the configuration's cost accounting register/report; do not substitute sales amount |
| operation_type | Document business type | Exactly SALE or RETURN |

The current model assumes one reporting currency (fictional RUB in the demo). A multi-currency deployment must add currency, exchange-rate date and normalized reporting-currency amounts before aggregating revenue or margin. A multi-organization deployment must add organization to the grain and all relevant keys.

## Stable identity and corrections

1. Use the 1C reference UUID as the source identifier. A document number alone is not unique across years, organizations or document types.
2. Keep the line number stable for the lifetime of the source document line.
3. Re-export a correction with the same business key; the ETL updates the existing row.
4. If a posted document is deleted, unposted or its line is removed, the current upsert contract does not infer a deletion from absence. Implement an explicit tombstone/cancellation feed or a controlled full-period reconciliation before production use.
5. For incremental extraction, use a modification timestamp/change-registration mechanism with an overlap window, not only the document date. Late postings and backdated corrections otherwise disappear from the next delivery.
6. Keep the raw delivery immutable and retain the file checksum and extraction parameters in the exchange log.

## Returns and cost accounting

Returns must be exported as separate typed operations with negative quantity, revenue and cost. Do not mix returns into ordinary sale lines without an explicit operation type. Verify how the target configuration posts customer returns and whether cost is restored at original or current valuation; that accounting policy affects margin.

The example sales query selects sales line amount, but **cost is configuration-specific** and must be joined from the correct cost register or reconciled report. Do not populate `cost` with `revenue` or a guessed field.

## Inventory snapshot

The snapshot grain is exactly one row per `snapshot_date + product_id + warehouse_id`. Include zero balances where the business requires a complete stock matrix; otherwise the absence of a row is ambiguous (zero stock versus missing extraction). Confirm whether the selected 1C virtual table reports available stock, physical stock, reserved stock or a different measure. SmartStock's replenishment logic currently treats `stock_quantity` as usable stock.

## Acceptance checks before production

- Compare document count, line count, quantity, revenue and cost with standard 1C reports for the same organization and date window.
- Reconcile returns independently.
- Verify that UUIDs remain stable across repeated exports.
- Re-run the same delivery twice and confirm no row-count growth.
- Re-export a corrected line and confirm exactly one row changes.
- Test posted, unposted, cancelled and backdated documents.
- Validate the snapshot timestamp and stock availability definition.
- Run a controlled test on a copy of the infobase; never point an unverified export at production credentials.

## Configuration sign-off

Record the 1C configuration name/version, exact metadata paths, cost source, VAT policy, organization scope, currency policy, warehouse stock definition, timezone and deletion/cancellation behavior in a deployment-specific mapping file. The repository cannot claim certified 1C compatibility until these checks pass against a real infobase.
