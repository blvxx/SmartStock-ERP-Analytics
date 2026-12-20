# ETL reconciliation and KPI methodology

This page documents the row-count balance and the calculations exposed by the Streamlit dashboard. The implementation is shared by `src/smartstock/reconciliation.py`, `src/smartstock/kpi_catalog.py` and the ETL audit record.

## Row-count reconciliation

Each successful ETL run stores an immutable JSON snapshot in `etl_runs.reconciliation`. A snapshot is also retained when a later stage of the same run fails, provided source validation and reference checks have already completed.

The core balance covers the four required source entities:

| Entity | Source file | Validation reject stage | Reference reject stage |
|---|---|---|---|
| Sales | `sales.csv` | Required values, finite amounts, signed SALE/RETURN rules, positive integer line number and duplicate document-line key | Unknown product or warehouse |
| Products | `products.csv` | Required/non-empty attributes, finite non-negative cost, valid lead time and duplicate product key | Not separately applied |
| Warehouses | `warehouses.csv` | Required/non-empty identifiers and labels, duplicate warehouse key | Not separately applied |
| Inventory | `inventory.csv` | Valid date, finite non-negative stock/cost and duplicate snapshot/product/warehouse key | Unknown product or warehouse |

For each entity:

```text
rejected_rows = validation_rejected_rows + reference_rejected_rows
unaccounted_rows = source_rows - accepted_rows - rejected_rows
```

The overall balance is:

```text
source_rows = accepted_rows + rejected_rows
```

The run is balanced only when every entity has zero unaccounted rows. A negative or positive unaccounted value is kept visible and fails the balance check; counts are not silently forced to match.

The following terms are intentionally different:

- **Validation rejected:** a row failed its own entity's field, value, sign, date, uniqueness or numeric rules.
- **Reference rejected:** a row passed its own entity validation but referenced a product or warehouse absent from the accepted dimension extract.
- **Accepted:** a row remained after both applicable stages.
- **Source rows:** rows read from the immutable, hashed CSV archive and projected onto the current contract columns. Additive unrecognised columns do not change row counts.

The JSON contains counts and entity names only. It does not store raw cell values, product/document identifiers or sample rows.

### Optional procurement inputs

`supplier_terms.csv` and `open_purchase_orders.csv` are optional and remain outside the four-entity core balance. Each file has its own row balance: source rows = accepted rows + validation-rejected rows. Valid rows continue to procurement planning even when other rows in the same file are rejected.

The persisted snapshot reports rejection counts by reason code (for example, duplicate supplier/product keys, negative supplier cost, invalid order dates or received quantity greater than ordered quantity). A row may carry more than one reason, so reason-code counts can sum to more than the rejected-row total. No cell values or business identifiers are copied into the reconciliation JSON; the immutable source batch archive remains the source for row-level investigation.

Older reconciliation snapshots keep their legacy `rows_read` count and explicitly mark row-level rejection counts as unavailable. New snapshots use reconciliation version 2 for the expanded optional-input structure.

Runs created before Alembic revision `20261218_0017` have no reconciliation snapshot. Failed runs that stop before source validation/reference checking also have no complete balance.

## KPI catalogue

The Streamlit page **Reconciliation and methodology** renders the shared catalogue in `src/smartstock/kpi_catalog.py`. Key rules:

| KPI | Formula / rule | Important scope |
|---|---|---|
| Revenue | `SUM(revenue)` | Signed SALE and RETURN amounts |
| Cost | `SUM(cost)` | Returns carry negative cost |
| Gross profit | `SUM(revenue - cost)` | Excludes operating/tax/finance costs |
| Gross margin | `SUM(gross_profit) / SUM(revenue)` | Undefined at zero net revenue |
| ABC | Cumulative share of positive-clipped net SKU revenue: A to 80%, B to 95%, C thereafter | All loaded history; returns reduce net revenue |
| XYZ | Population CV of monthly gross SALE demand | Zero-sales months included; X ≤10%, Y ≤25%, Z >25% |
| Replenishment safety stock | `1.65 × population_std(daily demand) × sqrt(lead_time)` | Daily gross SALE demand; demonstration z-score |
| Reorder point | `average_daily_demand × lead_time + safety_stock` | Lead time defaults to 7 days only when product data is absent |
| Suggested replenishment | `ceil(max(0, target_stock - current_stock))` where `target_stock = average_daily_demand × (lead_time + 14) + safety_stock` | Fourteen days of target cover beyond lead time |
| Inventory value | `current_stock × unit_cost` | Latest product/warehouse snapshot |
| Days of cover | `current_stock / 30-day average daily gross SALE demand` | Undefined when demand is zero |
| Excess / shortage | `max(0, stock - target)` / `max(0, target - stock)`; target = 30 days of demand | Value is units multiplied by unit cost |
| Annual holding cost estimate | `inventory_value × 25%` | Explicit carrying-cost assumption |
| Stockout exposure proxy | Recent daily gross margin × 7 when stock is below the 30-day target | At-risk estimate, not observed lost sales |
| Net procurement need | `max(0, supplier-specific suggested qty - eligible open inbound qty)` | OPEN/PARTIAL inbound due by planned supplier arrival |
| Procurement value | `order_qty × supplier_unit_cost` | MOQ/pack rounding; budget allocation can block a full line |
| Forecast WAPE | `SUM(abs(actual - forecast)) / SUM(actual)` | Matured forecast dates only; undefined when actual sum is zero |

The full catalogue includes MAE, RMSE and P1–P4 commercial priority rules, together with calculation scopes and caveats.

## How to inspect

1. Run `smartstock migrate` to apply the reconciliation migration.
2. Run `smartstock run` with the synthetic or contract-compliant source extracts.
3. Open Streamlit and select **Сверка и методология** in the sidebar.
4. Review the latest run balance by entity and then the KPI formula catalogue.

The page shows the latest ETL run, not a reconstruction from the current-state `quality_rejects` table. That distinction matters because the quality table is refreshed by ETL, whereas each run's reconciliation JSON is retained in its audit row.
