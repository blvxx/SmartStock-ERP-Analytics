from __future__ import annotations

import numpy as np
import pandas as pd

from .segmentation import calculate_abc, calculate_xyz

PRIORITY_COLUMNS = [
    "product_id", "revenue", "gross_profit", "revenue_abc", "profit_abc",
    "xyz_class", "monthly_mean_demand", "demand_cv", "inventory_value",
    "excess_stock_value", "shortage_value", "stockout_exposure_value",
    "priority", "priority_reason",
]

def build_inventory_priority(sales: pd.DataFrame, inventory_economics: pd.DataFrame) -> pd.DataFrame:
    """Combine commercial contribution, demand variability and stock exposure.

    The result is a decision-support queue, not an automated purchase order.
    Revenue and gross-profit ABC classes are calculated independently.
    """
    required_sales = {"product_id", "revenue", "gross_profit", "date", "quantity"}
    missing = required_sales - set(sales.columns)
    if missing:
        raise ValueError(f"Missing sales columns: {sorted(missing)}")
    required_economics = {"product_id", "inventory_value", "excess_stock_value", "shortage_value", "stockout_exposure_value"}
    missing = required_economics - set(inventory_economics.columns)
    if missing:
        raise ValueError(f"Missing inventory economics columns: {sorted(missing)}")

    sale_rows = sales.copy()
    if 'operation_type' in sale_rows:
        sale_rows = sale_rows[sale_rows['operation_type'].astype(str).str.upper().eq('SALE')]
    else:
        sale_rows = sale_rows[pd.to_numeric(sale_rows['quantity'], errors='coerce').gt(0)]
    if sale_rows.empty:
        commercial = pd.DataFrame(columns=["product_id", "revenue", "gross_profit", "revenue_abc", "profit_abc"])
        xyz = pd.DataFrame(columns=["product_id", "monthly_mean_demand", "demand_cv", "xyz_class"])
    else:
        commercial = sale_rows.groupby('product_id', as_index=False).agg(revenue=('revenue', 'sum'), gross_profit=('gross_profit', 'sum'))
        revenue_abc = calculate_abc(commercial[['product_id', 'revenue']].rename(columns={'revenue': 'revenue_net'}), value_col='revenue_net')[['product_id', 'abc_class']].rename(columns={'abc_class': 'revenue_abc'})
        profit_abc = calculate_abc(commercial[['product_id', 'gross_profit']].rename(columns={'gross_profit': 'profit'}), value_col='profit')[['product_id', 'abc_class']].rename(columns={'abc_class': 'profit_abc'})
        commercial = commercial.merge(revenue_abc, on='product_id', how='left').merge(profit_abc, on='product_id', how='left')
        xyz = calculate_xyz(sale_rows)

    econ = inventory_economics.groupby('product_id', as_index=False).agg(
        inventory_value=('inventory_value', 'sum'), excess_stock_value=('excess_stock_value', 'sum'),
        shortage_value=('shortage_value', 'sum'), stockout_exposure_value=('stockout_exposure_value', 'sum'))
    result = commercial.merge(xyz, on='product_id', how='outer').merge(econ, on='product_id', how='outer')
    for column in ('revenue', 'gross_profit', 'inventory_value', 'excess_stock_value', 'shortage_value', 'stockout_exposure_value', 'monthly_mean_demand'):
        if column in result:
            result[column] = pd.to_numeric(result[column], errors='coerce').fillna(0.0)
    for column in ('revenue_abc', 'profit_abc'):
        if column not in result:
            result[column] = 'C'
        result[column] = result[column].fillna('C')
    if 'xyz_class' not in result:
        result['xyz_class'] = 'Z'
    result['xyz_class'] = result['xyz_class'].fillna('Z')
    result['demand_cv'] = pd.to_numeric(result.get('demand_cv'), errors='coerce')

    priorities, reasons = [], []
    for row in result.itertuples(index=False):
        important = row.revenue_abc == 'A' or row.profit_abc == 'A'
        relevant = important or row.revenue_abc == 'B' or row.profit_abc == 'B'
        shortage = row.shortage_value > 0 or row.stockout_exposure_value > 0
        excess = row.excess_stock_value > 0
        if important and shortage:
            priority, reason = 'P1', 'Высокий вклад в выручку/прибыль и риск дефицита'
        elif important:
            priority, reason = 'P2', 'Высокий вклад в выручку или валовую прибыль'
        elif relevant and shortage:
            priority, reason = 'P2', 'Значимый коммерческий вклад и риск дефицита'
        elif shortage:
            priority, reason = 'P3', 'Есть риск дефицита; проверьте спрос и срок поставки'
        elif excess:
            priority, reason = 'P3', 'Избыточный запас связывает оборотный капитал'
        else:
            priority, reason = 'P4', 'Плановый контроль'
        if row.xyz_class == 'Z' and priority in {'P1', 'P2'}:
            reason += '; спрос нестабилен — проверьте прогноз вручную'
        priorities.append(priority); reasons.append(reason)
    result['priority'], result['priority_reason'] = priorities, reasons
    result['_priority_order'] = result['priority'].map({'P1': 1, 'P2': 2, 'P3': 3, 'P4': 4})
    result = result.sort_values(['_priority_order', 'stockout_exposure_value', 'shortage_value', 'revenue'], ascending=[True, False, False, False])
    return result.reindex(columns=PRIORITY_COLUMNS).reset_index(drop=True)