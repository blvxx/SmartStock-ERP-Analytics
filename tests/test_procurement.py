import pandas as pd
import pytest
from smartstock.procurement import build_procurement_plan

def _inputs():
    replenishment = pd.DataFrame([
        {'product_id':'A','warehouse_id':'W1','product_name':'A','current_stock':2,'snapshot_date':'2026-01-01','suggested_order_qty':7,'lead_time_days':4,'avg_daily_demand':1,'daily_demand_std':0,'stockout_risk':True},
        {'product_id':'B','warehouse_id':'W1','product_name':'B','current_stock':20,'snapshot_date':'2026-01-01','suggested_order_qty':8,'lead_time_days':3,'avg_daily_demand':2,'daily_demand_std':0,'stockout_risk':True},
    ])
    terms = pd.DataFrame([
        {'supplier_id':'S1','product_id':'A','min_order_qty':5,'pack_multiple':4,'unit_cost':10,'lead_time_days':4,'active':True},
        {'supplier_id':'S2','product_id':'B','min_order_qty':2,'pack_multiple':2,'unit_cost':5,'lead_time_days':3,'active':True},
    ])
    orders = pd.DataFrame([
        {'purchase_order_id':'PO1','line_number':1,'supplier_id':'S1','product_id':'A','warehouse_id':'W1','ordered_qty':4,'received_qty':1,'expected_receipt_date':'2026-01-04','status':'PARTIAL'},
        {'purchase_order_id':'PO2','line_number':1,'supplier_id':'S2','product_id':'B','warehouse_id':'W1','ordered_qty':20,'received_qty':0,'expected_receipt_date':'2026-01-20','status':'OPEN'},
        {'purchase_order_id':'PO3','line_number':1,'supplier_id':'S2','product_id':'B','warehouse_id':'W1','ordered_qty':5,'received_qty':3,'expected_receipt_date':'2025-12-30','status':'PARTIAL'},
    ])
    priority = pd.DataFrame([{'product_id':'A','priority':'P1','stockout_exposure_value':100},{'product_id':'B','priority':'P2','stockout_exposure_value':50}])
    return replenishment, terms, orders, priority

def test_open_inbound_is_deducted_and_order_obeys_pack_multiple():
    r,t,o,p = _inputs()
    result = build_procurement_plan(r,t,o,p).set_index('product_id')
    assert result.loc['A','inbound_qty'] == 3
    assert result.loc['A','net_requirement'] == 13
    assert result.loc['A','order_qty'] == 16
    assert result.loc['A','order_qty'] % 4 == 0

def test_late_inbound_does_not_cover_planned_receipt_horizon():
    r,t,o,p = _inputs()
    result = build_procurement_plan(r,t,o,p).set_index('product_id')
    assert result.loc['B','inbound_qty'] == 0
    assert result.loc['B','overdue_inbound_qty'] == 2

def test_budget_blocks_whole_moq_order_without_partial_violation():
    r,t,o,p = _inputs()
    result = build_procurement_plan(r,t,o,p,budget=100).set_index('product_id')
    assert result.loc['A','budget_status'] == 'BUDGET_BLOCKED'
    assert result.loc['A','order_qty'] == 0
    assert result.loc['B','budget_status'] == 'PROPOSED'
    assert result.loc['B','order_qty'] % 2 == 0

def test_missing_supplier_terms_are_explicit_not_guessed():
    r,t,o,p = _inputs()
    t = t[t.product_id != 'A']
    result = build_procurement_plan(r,t,o,p).set_index('product_id')
    assert result.loc['A','budget_status'] == 'MISSING_TERMS'
    assert result.loc['A','order_qty'] == 0

def test_invalid_budget_and_negative_supplier_cost_fail():
    r,t,o,p = _inputs()
    with pytest.raises(ValueError, match='budget'):
        build_procurement_plan(r,t,o,p,budget=-1)
    t.loc[t.product_id.eq('A'),'unit_cost'] = -1
    with pytest.raises(ValueError, match='negative'):
        build_procurement_plan(r,t,o,p)