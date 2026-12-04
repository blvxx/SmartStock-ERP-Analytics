from __future__ import annotations
import numpy as np
import pandas as pd

def add_sales_metrics(sales: pd.DataFrame) -> pd.DataFrame:
    out = sales.copy()
    out["gross_profit"] = out["revenue"] - out["cost"]
    out["gross_margin"] = np.where(out["revenue"].ne(0), out["gross_profit"] / out["revenue"], np.nan)
    out["month"] = pd.to_datetime(out["date"]).dt.to_period("M").astype(str)
    return out

def aggregate_product_sales(sales: pd.DataFrame) -> pd.DataFrame:
    if sales.empty:
        return pd.DataFrame(columns=["product_id", "quantity_net", "revenue_net", "cost_net", "gross_profit"])
    data = add_sales_metrics(sales)
    return data.groupby("product_id", as_index=False).agg(
        quantity_net=("quantity", "sum"),
        revenue_net=("revenue", "sum"),
        cost_net=("cost", "sum"),
        gross_profit=("gross_profit", "sum"),
        transaction_lines=("source_document_id", "count"),
    )

def calculate_turnover(cogs: float, average_inventory_value: float, days: int) -> dict:
    if days <= 0:
        raise ValueError("days must be positive")
    turnover = cogs / average_inventory_value if average_inventory_value > 0 else np.nan
    dio = average_inventory_value / cogs * days if cogs > 0 else np.nan
    return {"inventory_turnover": turnover, "dio_days": dio}
