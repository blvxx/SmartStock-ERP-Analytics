# Procurement planning

The procurement planner turns the replenishment baseline into a purchase proposal.
It does not create, approve, or transmit purchase orders.

## Inputs

- `supplier_terms.csv`: supplier/product mapping, MOQ, pack multiple, unit cost, lead time and active flag.
- `open_purchase_orders.csv`: order lines, ordered/received quantities, expected receipt date and status.
- Existing replenishment mart: latest stock, gross demand, lead-time requirement and suggested order quantity.
- Optional product priority mart: P1–P4 and stockout exposure for budget allocation.

## Calculation

1. Select the active supplier with the lowest unit cost, then shortest lead time, for each SKU.
2. Recalculate target purchase quantity using the selected supplier's lead time, daily demand and demand standard deviation (same 14-day coverage and 1.65 service factor as the replenishment baseline).
3. Sum outstanding quantities from OPEN/PARTIAL order lines for the same product and warehouse when the expected receipt date is on/after the stock snapshot and no later than the new supplier's planned arrival date. Overdue open quantities are exposed separately and are not assumed to arrive.
4. Round the requirement up to the supplier MOQ and pack multiple.
5. Allocate a user-supplied budget in priority order (P1→P4), then stockout exposure; if the full MOQ-compliant line does not fit, block the whole line rather than silently breaking MOQ or pack size.

## Statuses and assumptions

- `PROPOSED`: MOQ/pack-compliant order fits the available budget.
- `COVERED_BY_STOCK_OR_INBOUND`: no net requirement remains.
- `BUDGET_BLOCKED`: the full compliant line exceeds the remaining budget.
- `MISSING_TERMS`: no active supplier terms exist; no cost or supplier is invented.
- Inbound orders are only counted when due from the stock snapshot through the planned new-order arrival date; overdue open quantities are shown separately and excluded from available inbound stock.
- One preferred supplier is selected per product by lowest unit cost, then lead time and supplier ID. Freight, tax, rebates, supplier capacity, credit limits, shelf life, transfer orders and multi-supplier split sourcing are not modeled.
- The budget is an input to the planning run, not a financial approval or reservation.

Validate supplier master data and reconcile open purchase orders before acting on the proposal.