# Historical analytics and snapshot semantics

SmartStock keeps dated planning and classification outputs alongside its current-state marts.

## Persistent snapshots

Each successful ETL run writes the following records in the same database transaction as the derived marts:

- `replenishment_history`: one row per snapshot date, product and warehouse.
- `procurement_plan_history`: one row per snapshot date, product and warehouse, including supplier selection, inbound quantities, order decision and budget status.
- `inventory_priority_history`: one row per snapshot date and product, including revenue/profit ABC, XYZ, inventory exposure and P1–P4 priority.
- `abc_xyz_history`: one row per snapshot date and product.
- `forecast_evaluation_history`: one row per snapshot date, product and candidate model, preserving MAE, RMSE, WAPE and fold count.
- `forecast_vintages`: immutable forecast rows keyed by ETL run, product and forecast date. Each row retains the forecast origin snapshot, selected model, predicted units, validation WAPE and lead time.

The composite keys make reruns for the same snapshot date idempotent. A later snapshot date adds a new version and does not erase earlier history. Historical rows are only as complete as the source snapshots supplied to ETL; this is not event sourcing and does not reconstruct changes that were never exported.

The base `inventory` table already stores dated product/warehouse snapshots. Keep the snapshot date in source exports to preserve stock history.

## Reporting views

- `vw_star_fact_replenishment_history`
- `vw_star_fact_procurement_history`
- `vw_star_fact_inventory_priority_history`
- `vw_star_fact_abc_xyz_history`
- `vw_inventory_snapshot_trends`: dated stock value and stock-quantity movement against the previous available snapshot for each product/warehouse.
- `vw_forecast_accuracy_history`: dated rolling-backtest metrics by product and model.
- `vw_forecast_vintage_vs_actual`: compares each archived forecast version with actual gross SALE demand once the actual date is covered by the loaded sales data.
- `vw_forecast_vintage_accuracy`: aggregates matured vintage errors by ETL run, model and forecast horizon bucket (days 1–7, 8–14, 15+).
- `vw_forecast_vs_actual`

All historical facts expose an ISO date key compatible with `vw_dim_date`. Forecast-vs-actual aggregates actual `SALE` rows by product and date before joining, so return rows do not inflate demand and the result remains at product/date forecast grain. The current `demand_forecasts` table remains the latest forecast horizon. `forecast_vintages` separately preserves every ETL run, including repeated runs on the same inventory snapshot date, so forecast revisions can be compared without overwriting prior predictions. The vintage comparison treats dates later than the maximum loaded sales date as not yet observed (`actual_quantity` is NULL); dates up to that maximum are considered covered, and missing product/date sales are treated as zero. This assumes the sales export is complete through its maximum date. Model evaluation history remains a backtest scorecard, not a substitute for vintage-level realized accuracy.

## Operational notes

Apply migrations with `python -m smartstock.cli migrate` or run the ETL, which upgrades the schema before processing. Historical writes are part of the transactional derived-data load; a failed load rolls back its snapshot writes. SQLite is suitable for local development; PostgreSQL is recommended for shared workloads and BI.
