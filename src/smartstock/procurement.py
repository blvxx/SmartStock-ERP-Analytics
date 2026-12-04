from __future__ import annotations

import math
import pandas as pd

from .inventory import replenishment_recommendation

PROCUREMENT_COLUMNS = [
    'product_id', 'warehouse_id', 'product_name', 'supplier_id', 'priority',
    'snapshot_date', 'current_stock', 'suggested_order_qty', 'inbound_qty', 'overdue_inbound_qty',
    'net_requirement', 'min_order_qty', 'pack_multiple', 'unit_cost',
    'lead_time_days', 'order_qty', 'order_value', 'budget_status',
    'budget_remaining', 'decision_reason',
]
TERM_COLUMNS = ['supplier_id', 'product_id', 'min_order_qty', 'pack_multiple', 'unit_cost', 'lead_time_days', 'active']
OPEN_ORDER_COLUMNS = ['purchase_order_id', 'line_number', 'supplier_id', 'product_id', 'warehouse_id', 'ordered_qty', 'received_qty', 'expected_receipt_date', 'status']

def _empty(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    return frame.copy() if not frame.empty else pd.DataFrame(columns=columns)

def build_procurement_plan(
    replenishment: pd.DataFrame,
    supplier_terms: pd.DataFrame,
    open_purchase_orders: pd.DataFrame,
    inventory_priority: pd.DataFrame | None = None,
    budget: float | None = None,
) -> pd.DataFrame:
    """Build a budget-aware, MOQ/pack-compliant purchase proposal.

    Incoming quantities count only when an open order is expected by the
    replenishment recommendation's planned supplier lead-time arrival date.
    The result is a proposal; it never creates or sends a purchase order.
    """
    required_replenishment = {'product_id', 'warehouse_id', 'current_stock', 'snapshot_date', 'suggested_order_qty', 'lead_time_days', 'avg_daily_demand', 'daily_demand_std'}
    missing = required_replenishment - set(replenishment.columns)
    if missing:
        raise ValueError(f'Missing replenishment columns: {sorted(missing)}')
    missing = set(TERM_COLUMNS) - set(supplier_terms.columns)
    if missing:
        raise ValueError(f'Missing supplier term columns: {sorted(missing)}')
    missing = set(OPEN_ORDER_COLUMNS) - set(open_purchase_orders.columns)
    if missing:
        raise ValueError(f'Missing open purchase order columns: {sorted(missing)}')
    if budget is not None and (not math.isfinite(float(budget)) or float(budget) < 0):
        raise ValueError('budget must be a finite non-negative amount or None')

    terms = _empty(supplier_terms, TERM_COLUMNS).copy()
    orders = _empty(open_purchase_orders, OPEN_ORDER_COLUMNS).copy()
    if not terms.empty:
        for col in ('min_order_qty', 'pack_multiple', 'unit_cost', 'lead_time_days'):
            terms[col] = pd.to_numeric(terms[col], errors='coerce')
        if terms[['min_order_qty', 'pack_multiple', 'unit_cost', 'lead_time_days']].isna().any().any():
            raise ValueError('Supplier terms contain non-numeric or missing quantities/costs')
        if (terms[['min_order_qty', 'pack_multiple', 'unit_cost', 'lead_time_days']] < 0).any().any():
            raise ValueError('Supplier terms cannot contain negative values')
        if (terms['pack_multiple'] < 1).any() or terms['pack_multiple'].mod(1).ne(0).any() or (terms['min_order_qty'] < 0).any():
            raise ValueError('pack_multiple must be a positive integer and MOQ non-negative')
        if terms.duplicated(['supplier_id', 'product_id']).any():
            raise ValueError('Supplier terms contain duplicate supplier/product keys')
        terms['active'] = terms['active'].astype(str).str.lower().isin({'true', '1', 'yes', 'y'})
        terms = terms[terms['active']].sort_values(['product_id', 'unit_cost', 'lead_time_days', 'supplier_id'])
        terms = terms.drop_duplicates('product_id', keep='first')
    if not orders.empty:
        for col in ('ordered_qty', 'received_qty'):
            orders[col] = pd.to_numeric(orders[col], errors='coerce')
        if orders[['ordered_qty', 'received_qty']].isna().any().any():
            raise ValueError('Open purchase orders contain invalid quantities')
        if (orders[['ordered_qty', 'received_qty']] < 0).any().any():
            raise ValueError('Open purchase order quantities cannot be negative')
        if orders.duplicated(['purchase_order_id', 'line_number']).any():
            raise ValueError('Open purchase orders contain duplicate order-line keys')
        if (orders['received_qty'] > orders['ordered_qty']).any():
            raise ValueError('Received quantity cannot exceed ordered quantity')
        orders['expected_receipt_date'] = pd.to_datetime(orders['expected_receipt_date'], errors='coerce')
        if orders['expected_receipt_date'].isna().any():
            raise ValueError('Open purchase orders contain invalid expected receipt dates')
        orders['status'] = orders['status'].astype(str).str.upper()
        orders = orders[orders['status'].isin({'OPEN', 'PARTIAL'})].copy()
        orders['outstanding_qty'] = (orders['ordered_qty'] - orders['received_qty']).clip(lower=0)

    base = replenishment.copy()
    base['snapshot_date'] = pd.to_datetime(base['snapshot_date'])
    for col in ('current_stock', 'suggested_order_qty', 'lead_time_days'):
        base[col] = pd.to_numeric(base[col], errors='coerce').fillna(0)
    if inventory_priority is not None and not inventory_priority.empty:
        priority = inventory_priority[['product_id', 'priority', 'stockout_exposure_value']].drop_duplicates('product_id')
        base = base.merge(priority, on='product_id', how='left')
    else:
        base['priority'] = 'P4'
        base['stockout_exposure_value'] = 0.0
    base['priority'] = base['priority'].fillna('P4')
    base['stockout_exposure_value'] = pd.to_numeric(base['stockout_exposure_value'], errors='coerce').fillna(0)
    base = base.merge(terms.drop(columns=['active'], errors='ignore').rename(columns={'lead_time_days': 'supplier_lead_time_days'}), on='product_id', how='left')

    rows = []
    for row in base.itertuples(index=False):
        term_exists = pd.notna(row.supplier_id)
        supplier_lead = float(row.supplier_lead_time_days) if pd.notna(row.supplier_lead_time_days) else float(row.lead_time_days)
        if not math.isfinite(supplier_lead) or supplier_lead < 0:
            raise ValueError('Lead time must be finite and non-negative')
        inbound = 0.0
        overdue_inbound = 0.0
        if not orders.empty:
            due_by = pd.Timestamp(row.snapshot_date).normalize() + pd.Timedelta(days=supplier_lead)
            matching_product = orders[
                orders['product_id'].astype(str).eq(str(row.product_id))
                & orders['warehouse_id'].astype(str).eq(str(row.warehouse_id))
            ]
            snapshot = pd.Timestamp(row.snapshot_date).normalize()
            overdue_inbound = float(matching_product.loc[matching_product['expected_receipt_date'].lt(snapshot), 'outstanding_qty'].sum())
            matching = matching_product[
                matching_product['expected_receipt_date'].ge(snapshot)
                & matching_product['expected_receipt_date'].le(due_by)
            ]
            inbound = float(matching['outstanding_qty'].sum())
        supplier_recommendation = replenishment_recommendation(
            float(row.current_stock), float(row.avg_daily_demand), supplier_lead,
            float(row.daily_demand_std), target_cover_days=14, z_score=1.65,
        )
        supplier_suggested_qty = int(supplier_recommendation['suggested_order_qty'])
        gross_need = max(0.0, float(supplier_suggested_qty) - inbound)
        if not term_exists:
            supplier_id, minimum, pack, cost = None, 0.0, 1.0, 0.0
            quantity, value, status = 0, 0.0, 'MISSING_TERMS'
            reason = 'Не заданы активные условия поставщика'
        else:
            supplier_id = str(row.supplier_id)
            minimum = float(row.min_order_qty)
            pack = float(row.pack_multiple)
            cost = float(row.unit_cost)
            if gross_need <= 0:
                quantity, value, status = 0, 0.0, 'COVERED_BY_STOCK_OR_INBOUND'
                reason = 'Потребность покрыта остатком и ожидаемыми поставками'
            else:
                rounded = math.ceil(max(gross_need, minimum) / pack) * int(pack)
                quantity, value, status = int(rounded), float(rounded * cost), 'PROPOSED'
                reason = 'Потребность рассчитана по сроку поставки и округлена по MOQ/кратности упаковки'
        if overdue_inbound > 0:
            reason += '; есть просроченные открытые поставки — требуется подтверждение поставщика'
        rows.append({
            'product_id': row.product_id, 'warehouse_id': row.warehouse_id,
            'product_name': getattr(row, 'product_name', None), 'supplier_id': supplier_id,
            'priority': row.priority, 'snapshot_date': row.snapshot_date,
            'current_stock': float(row.current_stock),
            'suggested_order_qty': supplier_suggested_qty,
            'inbound_qty': inbound, 'overdue_inbound_qty': overdue_inbound, 'net_requirement': gross_need,
            'min_order_qty': minimum, 'pack_multiple': int(pack), 'unit_cost': cost,
            'lead_time_days': supplier_lead, 'order_qty': quantity, 'order_value': value,
            'budget_status': status, 'budget_remaining': None, 'decision_reason': reason,
            '_exposure': float(row.stockout_exposure_value),
        })

    result = pd.DataFrame(rows)
    if result.empty:
        return pd.DataFrame(columns=PROCUREMENT_COLUMNS)
    result['_priority_order'] = result['priority'].map({'P1': 1, 'P2': 2, 'P3': 3, 'P4': 4}).fillna(5)
    result = result.sort_values(['_priority_order', '_exposure', 'order_value', 'product_id'], ascending=[True, False, False, True])
    remaining = float(budget) if budget is not None else None
    for index, row in result.iterrows():
        if row['budget_status'] == 'PROPOSED' and remaining is not None:
            if row['order_value'] > remaining:
                result.at[index, 'order_qty'] = 0
                result.at[index, 'order_value'] = 0.0
                result.at[index, 'budget_status'] = 'BUDGET_BLOCKED'
                result.at[index, 'decision_reason'] = 'Полный заказ по MOQ/кратности превышает остаток бюджета'
            else:
                remaining -= float(row['order_value'])
        result.at[index, 'budget_remaining'] = remaining
    return result.drop(columns=['_priority_order', '_exposure']).reindex(columns=PROCUREMENT_COLUMNS).reset_index(drop=True)