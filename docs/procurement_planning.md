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
2. Sum outstanding quantities from OPEN/PARTIAL order lines for the same product and warehouse when expected receipt is no later than the new supplier's lead-time arrival date.
3. Net requirement = max(0, replenishment suggested quantity − eligible inbound quantity).
4. Round the requirement up to the supplier MOQ and pack multiple.
5. Allocate a user-supplied budget in priority order (P1→P4), then stockout exposure; if the full MOQ-compliant line does not fit, block the whole line rather than silently breaking MOQ or pack size.

## Statuses and assumptions

- `PROPOSED`: MOQ/pack-compliant order fits the available budget.
- `COVERED_BY_STOCK_OR_INBOUND`: no net requirement remains.
- `BUDGET_BLOCKED`: the full compliant line exceeds the remaining budget.
- `MISSING_TERMS`: no active supplier terms exist; no cost or supplier is invented.
- Inbound orders are only counted when due by the planned new-order arrival date; overdue/open quantities are not assumed received.
- One preferred supplier is selected per product by lowest unit cost, then lead time and supplier ID. Freight, tax, rebates, supplier capacity, credit limits, shelf life, transfer orders and multi-supplier split sourcing are not modeled.
- The budget is an input to the planning run, not a financial approval or reservation.

Validate supplier master data and reconcile open purchase orders before acting on the proposal.