from __future__ import annotations
import math
import pandas as pd

def calculate_safety_stock(daily_demand_std: float, lead_time_days: float, z_score: float = 1.65) -> float:
    if daily_demand_std < 0 or lead_time_days < 0 or z_score < 0:
        raise ValueError("Standard deviation, lead time and z-score must be non-negative")
    return z_score * daily_demand_std * math.sqrt(lead_time_days)

def calculate_reorder_point(avg_daily_demand: float, lead_time_days: float, safety_stock: float) -> float:
    if min(avg_daily_demand, lead_time_days, safety_stock) < 0:
        raise ValueError("Inputs must be non-negative")
    return avg_daily_demand * lead_time_days + safety_stock

def replenishment_recommendation(current_stock: float, avg_daily_demand: float, lead_time_days: float, daily_demand_std: float, target_cover_days: int = 14, z_score: float = 1.65) -> dict:
    if current_stock < 0 or target_cover_days <= 0:
        raise ValueError("Stock must be non-negative and target_cover_days positive")
    safety = calculate_safety_stock(daily_demand_std, lead_time_days, z_score)
    rop = calculate_reorder_point(avg_daily_demand, lead_time_days, safety)
    target_stock = avg_daily_demand * (lead_time_days + target_cover_days) + safety
    order_qty = max(0.0, target_stock - current_stock)
    return {"safety_stock": safety, "reorder_point": rop, "stockout_risk": current_stock <= rop, "suggested_order_qty": math.ceil(order_qty)}

def inventory_kpis(inventory: pd.DataFrame, sales: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    if inventory.empty:
        return pd.DataFrame()
    inv = inventory.copy()
    inv["snapshot_date"] = pd.to_datetime(inv["snapshot_date"])
    inv["stock_value"] = inv["stock_quantity"] * inv["unit_cost"]
    avg = inv.groupby("product_id", as_index=False).agg(current_stock=("stock_quantity", "last"), avg_stock=("stock_quantity", "mean"), avg_stock_value=("stock_value", "mean"))
    if not sales.empty:
        s = sales.copy()
        s["date"] = pd.to_datetime(s["date"])
        days = max(1, (s["date"].max() - s["date"].min()).days + 1)
        demand = s.groupby("product_id", as_index=False).agg(net_qty=("quantity", "sum"), demand_std=("quantity", "std"), cogs=("cost", "sum"))
        demand["avg_daily_demand"] = demand["net_qty"].clip(lower=0) / days
        demand["daily_demand_std"] = demand["demand_std"].fillna(0)
        avg = avg.merge(demand, on="product_id", how="left")
        avg["avg_daily_demand"] = avg["avg_daily_demand"].fillna(0)
        avg["daily_demand_std"] = avg["daily_demand_std"].fillna(0)
        avg["reorder_point"] = avg.apply(lambda r: calculate_reorder_point(r.avg_daily_demand, float(products.set_index("product_id").get("lead_time_days", pd.Series(dtype=float)).get(r.product_id, 7)), calculate_safety_stock(r.daily_demand_std, float(products.set_index("product_id").get("lead_time_days", pd.Series(dtype=float)).get(r.product_id, 7)))), axis=1)
    return avg.merge(products[["product_id", "product_name", "category", "lead_time_days"]], on="product_id", how="left")
