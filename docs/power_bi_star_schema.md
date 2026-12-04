# Power BI star schema

Migration `20261205_0010` publishes a conformed, read-only reporting layer over the operational and analytical tables. It is designed for import mode or DirectQuery in Power BI and works on SQLite and PostgreSQL.

## Dimensions

| View | Key | Purpose |
|---|---|---|
| `vw_dim_product` | `product_id` | Product, category, unit, default cost and lead time |
| `vw_dim_warehouse` | `warehouse_id` | Warehouse labels |
| `vw_dim_supplier` | `supplier_id` | Supplier identifiers currently present in supplier terms or procurement proposals |
| `vw_dim_date` | `date_key` | Observed calendar dates shared by all facts |

The date key is an ISO date string (`YYYY-MM-DD`) for cross-database compatibility. The date view exposes year, quarter, month, day and year-month. It contains dates currently present in one or more fact sources; it is not a continuous date spine. If a report needs zero-activity days, create a continuous calendar in Power Query or a dedicated Power BI date table and relate it to the ISO date key.

## Facts and grains

| View | Grain | Measures / attributes |
|---|---|---|
| `vw_star_fact_sales` | One source document line | Quantity, revenue, cost, gross profit, gross margin; SALE and RETURN rows retained |
| `vw_star_fact_inventory` | One product × warehouse × snapshot date | Stock quantity, unit cost, inventory value |
| `vw_star_fact_replenishment` | One current product × warehouse planning row; `snapshot_date` is descriptive, not a historical key | Current stock, demand, safety stock, reorder point, stockout flag, suggested quantity |
| `vw_star_fact_forecast` | One product × forecast date | Forecast quantity, model, validation WAPE |
| `vw_star_fact_procurement` | One current product × warehouse procurement proposal | Supplier, priority, inbound quantities, order quantity/value, budget status |
| `vw_star_fact_replenishment_history` | One product × warehouse × snapshot date | Historical stock, demand, safety stock, reorder point and recommendation |
| `vw_star_fact_procurement_history` | One product × warehouse × snapshot date | Historical supplier, inbound, order and budget decisions |
| `vw_star_fact_inventory_priority_history` | One product × snapshot date | Historical ABC/XYZ, inventory exposure and P1–P4 priority |
| `vw_star_fact_abc_xyz_history` | One product × snapshot date | Historical revenue ABC and demand XYZ classifications |
| `vw_forecast_vs_actual` | One product × latest retained forecast date | Latest forecast and actual gross SALE demand when the sales export covers that date |
| `vw_forecast_vintage_vs_actual` | One ETL run × product × forecast date | Immutable forecast vintage, origin snapshot, lead time, actual demand when matured and error |
| `vw_forecast_vintage_accuracy` | One ETL run × model × horizon bucket | Matured forecast count, MAE, WAPE and actual/forecast units |

The existing `vw_fact_sales` and `vw_fact_inventory` enriched views remain available for backward compatibility. The `vw_star_fact_*` views intentionally expose foreign keys and measures without joining dimensions into facts.

## Power BI relationships

Create one-to-many, single-direction relationships from dimensions to facts:

- `vw_dim_product[product_id]` → each fact's `product_id`.
- `vw_dim_warehouse[warehouse_id]` → inventory, replenishment and procurement facts' `warehouse_id`.
- `vw_dim_date[date_key]` → each fact's `date_key`. For `vw_forecast_vintage_vs_actual`, use `date_key` as the forecast date; use `snapshot_date_key` as a separate role-playing date relationship when filtering forecast origins.
- `vw_dim_supplier[supplier_id]` → current and historical procurement facts' `supplier_id`.

Sales, forecast, replenishment and procurement are not warehouse-grained in every source contract; do not fabricate warehouse keys where they do not exist. Avoid fact-to-fact relationships and many-to-many joins. Build measures on each fact independently to prevent fan-out.

## Suggested starter measures

```DAX
Sales Revenue = CALCULATE(SUM(vw_star_fact_sales[revenue]), vw_star_fact_sales[operation_type] = "SALE")
Gross Profit = SUM(vw_star_fact_sales[gross_profit])
Inventory Value = SUM(vw_star_fact_inventory[inventory_value])
Suggested Order Units = SUM(vw_star_fact_replenishment[suggested_order_qty])
Procurement Value = SUM(vw_star_fact_procurement[order_value])
Forecast Units = SUM(vw_star_fact_forecast[forecast_quantity])
```

Returns are retained in the sales fact with signed amounts. The sample Sales Revenue measure deliberately isolates SALE operations; create a separate returns measure when required. Validate measure semantics and filter propagation in the actual PBIX model.

## Refresh and limitations

Run the ETL before refreshing the Power BI dataset. The current replenishment and procurement marts are rebuilt to the latest proposal. Historical planning/classification snapshots are persisted in separate `*_history` tables and exposed as dedicated facts; reruns for a date are idempotent. `vw_forecast_vs_actual` compares the currently retained forecast horizon with actual gross SALE demand (returns excluded). Immutable forecast versions are retained in `forecast_vintages` and exposed through `vw_forecast_vintage_vs_actual` and `vw_forecast_vintage_accuracy`. Future dates beyond the maximum loaded sales date remain unevaluated (NULL actuals); the export is assumed complete through its maximum date. Product and warehouse attributes represent their current loaded values; historical attribute changes are not tracked. Forecasts are product-level across all warehouses in the current pipeline. Procurement facts are planning proposals, not posted purchase orders.

Connect Power BI to the same PostgreSQL database for shared/team reporting. SQLite is suitable for local development; Power BI's SQLite connector availability depends on the installed connector/driver, so PostgreSQL is the recommended shared BI endpoint.


For snapshot write semantics, transactional guarantees and history limitations, see [historical analytics](historical_analytics.md).


Forecast-vintage semantics and the completeness assumption for actuals are documented in [historical analytics](historical_analytics.md).
