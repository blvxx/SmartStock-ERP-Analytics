from __future__ import annotations
import math
import pandas as pd

def calculate_safety_stock(daily_demand_std: float, lead_time_days: float, z_score: float = 1.65) -> float:
    if min(daily_demand_std, lead_time_days, z_score) < 0:
        raise ValueError("Inputs must be non-negative")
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
    return {"safety_stock": safety, "reorder_point": rop, "stockout_risk": current_stock <= rop, "suggested_order_qty": math.ceil(max(0.0, target_stock-current_stock))}

REPLENISHMENT_COLUMNS = [
    "product_id", "warehouse_id", "current_stock", "snapshot_date",
    "avg_daily_demand", "daily_demand_std", "product_name", "category",
    "lead_time_days", "safety_stock", "reorder_point", "stockout_risk",
    "suggested_order_qty", "stock_status",
]

def build_replenishment(inventory: pd.DataFrame, sales: pd.DataFrame, products: pd.DataFrame, target_cover_days: int = 14, z_score: float = 1.65) -> pd.DataFrame:
    """Build latest stock and reorder recommendations at product/warehouse grain."""
    if inventory.empty:
        return pd.DataFrame(columns=REPLENISHMENT_COLUMNS)
    inv=inventory.copy()
    inv["snapshot_date"]=pd.to_datetime(inv["snapshot_date"])
    latest=inv.sort_values("snapshot_date").groupby(["product_id","warehouse_id"],as_index=False).tail(1)
    latest=latest[["product_id","warehouse_id","stock_quantity","snapshot_date"]].rename(columns={"stock_quantity":"current_stock"})
    sales=sales.copy()
    if not sales.empty:
        if "operation_type" in sales.columns:
            sales=sales[sales["operation_type"].astype(str).str.upper().eq("SALE")].copy()
        else:
            sales=sales[pd.to_numeric(sales["quantity"],errors="coerce").gt(0)].copy()
        sales["date"]=pd.to_datetime(sales["date"])
        calendar=pd.date_range(sales["date"].min().normalize(),sales["date"].max().normalize(),freq="D")
    else:
        calendar=pd.DatetimeIndex([])
    demand_rows=[]
    for row in latest[["product_id","warehouse_id"]].itertuples(index=False):
        group=sales[(sales["product_id"]==row.product_id)&(sales["warehouse_id"]==row.warehouse_id)] if not sales.empty else pd.DataFrame()
        if len(calendar):
            daily=group.groupby(group["date"].dt.normalize())["quantity"].sum().reindex(calendar,fill_value=0).clip(lower=0)
            mean=float(daily.mean()); std=float(daily.std(ddof=0))
        else:
            mean=0.0; std=0.0
        demand_rows.append({"product_id":row.product_id,"warehouse_id":row.warehouse_id,"avg_daily_demand":mean,"daily_demand_std":std})
    demand=pd.DataFrame(demand_rows)
    result=latest.merge(demand,on=["product_id","warehouse_id"],how="left").merge(products[["product_id","product_name","category","lead_time_days"]],on="product_id",how="left")
    result["lead_time_days"]=result["lead_time_days"].fillna(7).astype(float)
    calc=result.apply(lambda r: replenishment_recommendation(float(r.current_stock),float(r.avg_daily_demand),float(r.lead_time_days),float(r.daily_demand_std),target_cover_days,z_score),axis=1)
    result=pd.concat([result,pd.DataFrame(calc.tolist(),index=result.index)],axis=1)
    result["stock_status"]=result["stockout_risk"].map({True:"REORDER","False":"OK",False:"OK"})
    return result.sort_values(["stockout_risk","suggested_order_qty"],ascending=[False,False]).reset_index(drop=True)
