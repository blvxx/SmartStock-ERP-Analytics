from __future__ import annotations

import numpy as np
import pandas as pd

ECONOMICS_COLUMNS = [
    "product_id", "warehouse_id", "snapshot_date", "product_name", "category",
    "current_stock", "unit_cost", "inventory_value", "avg_daily_demand",
    "days_of_cover", "target_stock_units", "excess_stock_units",
    "excess_stock_value", "shortage_units", "shortage_value",
    "annual_holding_cost_estimate", "stockout_exposure_value",
]


def build_inventory_economics(
    inventory: pd.DataFrame,
    sales: pd.DataFrame,
    products: pd.DataFrame,
    target_cover_days: int = 30,
    holding_cost_rate: float = 0.25,
    stockout_exposure_days: int = 7,
) -> pd.DataFrame:
    """Estimate working capital, excess stock and replenishment exposure by SKU/location.

    Stockout exposure is a cost-at-risk proxy based on expected lost gross margin,
    not a booked loss. Excess stock is stock above target demand coverage.
    """
    if target_cover_days < 1 or stockout_exposure_days < 1:
        raise ValueError("coverage horizons must be positive")
    if not 0 <= holding_cost_rate <= 1:
        raise ValueError("holding_cost_rate must be between 0 and 1")
    if inventory.empty:
        return pd.DataFrame(columns=ECONOMICS_COLUMNS)

    inv = inventory.copy()
    inv["snapshot_date"] = pd.to_datetime(inv["snapshot_date"], errors="coerce")
    inv["stock_quantity"] = pd.to_numeric(inv["stock_quantity"], errors="coerce")
    inv["unit_cost"] = pd.to_numeric(inv["unit_cost"], errors="coerce")
    inv = inv.dropna(subset=["snapshot_date", "product_id", "warehouse_id", "stock_quantity"])
    if inv.empty:
        return pd.DataFrame(columns=ECONOMICS_COLUMNS)
    latest = (
        inv.sort_values("snapshot_date")
        .groupby(["product_id", "warehouse_id"], as_index=False)
        .tail(1)
        .copy()
    )

    demand = sales.copy()
    if not demand.empty:
        if "operation_type" in demand.columns:
            demand = demand[demand["operation_type"].astype(str).str.upper().eq("SALE")]
        else:
            demand = demand[pd.to_numeric(demand["quantity"], errors="coerce").gt(0)]
        demand["date"] = pd.to_datetime(demand["date"], errors="coerce")
        demand["quantity"] = pd.to_numeric(demand["quantity"], errors="coerce")
        demand = demand.dropna(subset=["date", "quantity"])
    else:
        demand = pd.DataFrame(columns=["date", "quantity", "product_id", "warehouse_id"])

    rows = []
    for row in latest.itertuples(index=False):
        subset = demand[
            demand["product_id"].eq(row.product_id)
            & demand["warehouse_id"].eq(row.warehouse_id)
        ] if not demand.empty else demand
        if not subset.empty:
            end = pd.Timestamp(row.snapshot_date).normalize()
            start = end - pd.Timedelta(days=29)
            recent = subset[subset["date"].dt.normalize().between(start, end)]
            daily = recent.groupby(recent["date"].dt.normalize())["quantity"].sum()
            calendar = pd.date_range(start, end, freq="D")
            daily = daily.reindex(calendar, fill_value=0).clip(lower=0)
            avg_demand = float(daily.mean())
            daily_revenue = float(pd.to_numeric(recent.get("revenue", pd.Series(0, index=recent.index)), errors="coerce").fillna(0).sum() / 30)
            daily_cost = float(pd.to_numeric(recent.get("cost", pd.Series(0, index=recent.index)), errors="coerce").fillna(0).sum() / 30)
            daily_margin = max(0.0, daily_revenue - daily_cost)
        else:
            avg_demand = daily_margin = 0.0

        stock = max(0.0, float(row.stock_quantity))
        unit_cost = max(0.0, float(row.unit_cost)) if pd.notna(row.unit_cost) else 0.0
        product = products[products["product_id"].eq(row.product_id)] if not products.empty else products
        product_row = product.iloc[0] if not product.empty else {}
        product_unit_cost = pd.to_numeric(pd.Series([product_row.get("unit_cost", unit_cost)]), errors="coerce").iloc[0]
        if pd.notna(product_unit_cost) and unit_cost <= 0:
            unit_cost = max(0.0, float(product_unit_cost))
        days_cover = stock / avg_demand if avg_demand > 0 else np.inf
        target_units = avg_demand * target_cover_days
        excess_units = max(0.0, stock - target_units)
        shortage_units = max(0.0, target_units - stock)
        rows.append({
            "product_id": row.product_id,
            "warehouse_id": row.warehouse_id,
            "snapshot_date": row.snapshot_date,
            "product_name": product_row.get("product_name"),
            "category": product_row.get("category"),
            "current_stock": stock,
            "unit_cost": unit_cost,
            "inventory_value": stock * unit_cost,
            "avg_daily_demand": avg_demand,
            "days_of_cover": float(days_cover) if np.isfinite(days_cover) else None,
            "target_stock_units": target_units,
            "excess_stock_units": excess_units,
            "excess_stock_value": excess_units * unit_cost,
            "shortage_units": shortage_units,
            "shortage_value": shortage_units * unit_cost,
            "annual_holding_cost_estimate": stock * unit_cost * holding_cost_rate,
            "stockout_exposure_value": daily_margin * stockout_exposure_days if stock < target_units else 0.0,
        })
    return pd.DataFrame(rows, columns=ECONOMICS_COLUMNS).sort_values(
        ["excess_stock_value", "stockout_exposure_value"], ascending=[False, False]
    ).reset_index(drop=True)
