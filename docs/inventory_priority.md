# Inventory priority model

The inventory priority helper combines two independent commercial ABC rankings
(revenue and gross profit), XYZ demand variability, and inventory economics by SKU.
It creates a review queue for planners; it does not place orders automatically.

## Priority rules

| Priority | Rule |
|---|---|
| P1 | Revenue ABC A or gross-profit ABC A, with shortage value or stockout exposure |
| P2 | Revenue/profit ABC A without shortage, or ABC B with shortage |
| P3 | Other SKUs with shortage exposure, or any SKU with excess stock |
| P4 | Remaining SKUs for routine monitoring |

Revenue and profit ABC classes are calculated separately. Returns are excluded from
commercial demand and contribution rankings. XYZ class Z adds a manual-review warning
to P1/P2 because unstable demand makes a mechanical recommendation less reliable.

## Interpretation and limitations

- ABC thresholds use the existing 80% / 95% cumulative contribution defaults.
- XYZ uses monthly demand CV and the existing 10% / 25% thresholds.
- Inventory economics are aggregated across warehouses for a product-level queue.
- Shortage value is a target-stock gap valued at cost; stockout exposure is a gross-margin
  risk proxy. Neither is a booked loss.
- Supplier MOQ, pack multiples, open purchase orders, supplier capacity, cash budgets,
  and warehouse transfer constraints are not yet modeled.
- Inspect source freshness, lead times and open orders before buying.