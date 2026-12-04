from __future__ import annotations
import numpy as np
import pandas as pd

def calculate_abc(product_metrics: pd.DataFrame, value_col: str = "revenue_net", a_limit: float = 0.80, b_limit: float = 0.95) -> pd.DataFrame:
    if not 0 < a_limit < b_limit <= 1:
        raise ValueError("Require 0 < a_limit < b_limit <= 1")
    if value_col not in product_metrics:
        raise ValueError(f"Missing value column: {value_col}")
    out = product_metrics.copy()
    # Returns reduce net revenue; negative contributors do not distort the cumulative ranking.
    out["_abc_value"] = out[value_col].clip(lower=0)
    total = out["_abc_value"].sum()
    if total <= 0:
        out["revenue_share"] = 0.0
        out["cumulative_share"] = 0.0
        out["abc_class"] = "C"
        return out.drop(columns="_abc_value")
    out = out.sort_values(["_abc_value", "product_id"], ascending=[False, True]).reset_index(drop=True)
    out["revenue_share"] = out["_abc_value"] / total
    out["cumulative_share"] = out["revenue_share"].cumsum()
    # Classify using cumulative share before adding the current item; the item crossing a boundary stays in the prior class.
    prior = out["cumulative_share"] - out["revenue_share"]
    out["abc_class"] = np.select([prior < a_limit, prior < b_limit], ["A", "B"], default="C")
    return out.drop(columns="_abc_value")

def calculate_xyz(sales: pd.DataFrame, x_limit: float = 0.10, y_limit: float = 0.25) -> pd.DataFrame:
    if not 0 <= x_limit < y_limit:
        raise ValueError("Require 0 <= x_limit < y_limit")
    required = {"date", "product_id", "quantity"}
    if required - set(sales.columns):
        raise ValueError(f"Missing columns: {sorted(required - set(sales.columns))}")
    data = sales.copy()
    if "operation_type" in data.columns:
        data = data[data["operation_type"].astype(str).str.upper().eq("SALE")].copy()
    else:
        data = data[pd.to_numeric(data["quantity"], errors="coerce").gt(0)].copy()
    if data.empty:
        return pd.DataFrame(columns=["product_id", "monthly_mean_demand", "demand_cv", "xyz_class"])
    data["date"] = pd.to_datetime(data["date"])
    data["month"] = data["date"].dt.to_period("M")
    # Include zero-sales months across the observed period for every product.
    months = pd.period_range(data["month"].min(), data["month"].max(), freq="M")
    products = sorted(data["product_id"].dropna().unique())
    monthly = data.groupby(["product_id", "month"])["quantity"].sum().unstack(fill_value=0)
    monthly = monthly.reindex(index=products, columns=months, fill_value=0)
    # Net demand: returns reduce demand; negative monthly net demand is floored at zero for CV.
    monthly = monthly.clip(lower=0)
    mean = monthly.mean(axis=1)
    std = monthly.std(axis=1, ddof=0)
    cv = std.div(mean.replace(0, np.nan))
    classes = np.where(cv <= x_limit, "X", np.where(cv <= y_limit, "Y", "Z"))
    classes = np.where(mean.eq(0), "Z", classes)
    return pd.DataFrame({"product_id": products, "monthly_mean_demand": mean.values, "demand_cv": cv.values, "xyz_class": classes})

def build_abc_xyz(sales: pd.DataFrame) -> pd.DataFrame:
    metrics = sales.assign(revenue_net=sales["revenue"]).groupby("product_id", as_index=False).agg(revenue_net=("revenue_net", "sum"))
    abc = calculate_abc(metrics)
    xyz = calculate_xyz(sales)
    result = abc.merge(xyz, on="product_id", how="outer")
    result["abc_xyz"] = result["abc_class"].fillna("C") + "-" + result["xyz_class"].fillna("Z")
    return result
