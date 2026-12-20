import pandas as pd
import pytest
from smartstock.data_quality import validate_open_purchase_orders, validate_supplier_terms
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


def test_supplier_terms_validator_rejects_bad_rows_without_losing_valid_terms():
    frame = pd.DataFrame([
        {"supplier_id": "S-OK", "product_id": "P-OK", "min_order_qty": 0, "pack_multiple": 1, "unit_cost": 10, "lead_time_days": 4, "active": "yes"},
        {"supplier_id": " ", "product_id": "P-EMPTY", "min_order_qty": 0, "pack_multiple": 1, "unit_cost": 10, "lead_time_days": 4, "active": "true"},
        {"supplier_id": "S-NUM", "product_id": "P-NUM", "min_order_qty": "bad", "pack_multiple": 1, "unit_cost": 10, "lead_time_days": 4, "active": "true"},
        {"supplier_id": "S-PACK", "product_id": "P-PACK", "min_order_qty": 0, "pack_multiple": 1.5, "unit_cost": 10, "lead_time_days": 4, "active": "true"},
        {"supplier_id": "S-COST", "product_id": "P-COST", "min_order_qty": 0, "pack_multiple": 1, "unit_cost": -1, "lead_time_days": 4, "active": "true"},
        {"supplier_id": "S-LEAD", "product_id": "P-LEAD", "min_order_qty": 0, "pack_multiple": 1, "unit_cost": 10, "lead_time_days": float("inf"), "active": "true"},
        {"supplier_id": "S-ACTIVE", "product_id": "P-ACTIVE", "min_order_qty": 0, "pack_multiple": 1, "unit_cost": 10, "lead_time_days": 4, "active": "maybe"},
        {"supplier_id": "S-DUP", "product_id": "P-DUP", "min_order_qty": 0, "pack_multiple": 1, "unit_cost": 10, "lead_time_days": 4, "active": "true"},
        {"supplier_id": "S-DUP", "product_id": "P-DUP", "min_order_qty": 0, "pack_multiple": 1, "unit_cost": 11, "lead_time_days": 4, "active": "false"},
    ])

    accepted, rejected = validate_supplier_terms(frame)
    reason_counts = rejected["reject_reason"].value_counts().to_dict()

    assert accepted[["supplier_id", "product_id"]].values.tolist() == [["S-OK", "P-OK"]]
    assert bool(accepted.iloc[0]["active"]) is True
    assert reason_counts["missing_supplier_id"] == 1
    assert reason_counts["invalid_min_order_qty"] == 1
    assert reason_counts["invalid_pack_multiple"] == 1
    assert reason_counts["negative_unit_cost"] == 1
    assert reason_counts["invalid_lead_time_days"] == 1
    assert reason_counts["invalid_active_flag"] == 1
    assert reason_counts["duplicate_supplier_product_key"] == 2
    assert rejected["source_row_number"].min() == 3


def test_open_purchase_order_validator_rejects_invalid_lines_independently():
    frame = pd.DataFrame([
        {"purchase_order_id": "PO-OK", "line_number": 1, "supplier_id": "S1", "product_id": "P1", "warehouse_id": "W1", "ordered_qty": 10, "received_qty": 2, "expected_receipt_date": "2026-12-24", "status": "open"},
        {"purchase_order_id": "", "line_number": 1, "supplier_id": "S1", "product_id": "P2", "warehouse_id": "W1", "ordered_qty": 10, "received_qty": 0, "expected_receipt_date": "2026-12-24", "status": "OPEN"},
        {"purchase_order_id": "PO-LINE", "line_number": 0, "supplier_id": "S1", "product_id": "P3", "warehouse_id": "W1", "ordered_qty": 10, "received_qty": 0, "expected_receipt_date": "2026-12-24", "status": "OPEN"},
        {"purchase_order_id": "PO-ORDER", "line_number": 1, "supplier_id": "S1", "product_id": "P4", "warehouse_id": "W1", "ordered_qty": "bad", "received_qty": 0, "expected_receipt_date": "2026-12-24", "status": "OPEN"},
        {"purchase_order_id": "PO-RECEIVED", "line_number": 1, "supplier_id": "S1", "product_id": "P5", "warehouse_id": "W1", "ordered_qty": 10, "received_qty": 11, "expected_receipt_date": "2026-12-24", "status": "PARTIAL"},
        {"purchase_order_id": "PO-DATE", "line_number": 1, "supplier_id": "S1", "product_id": "P6", "warehouse_id": "W1", "ordered_qty": 10, "received_qty": 0, "expected_receipt_date": "not-a-date", "status": "OPEN"},
        {"purchase_order_id": "PO-STATUS", "line_number": 1, "supplier_id": "S1", "product_id": "P7", "warehouse_id": "W1", "ordered_qty": 10, "received_qty": 0, "expected_receipt_date": "2026-12-24", "status": "WAITING"},
        {"purchase_order_id": "PO-DUP", "line_number": 1, "supplier_id": "S1", "product_id": "P8", "warehouse_id": "W1", "ordered_qty": 10, "received_qty": 0, "expected_receipt_date": "2026-12-24", "status": "OPEN"},
        {"purchase_order_id": "PO-DUP", "line_number": 1, "supplier_id": "S1", "product_id": "P8", "warehouse_id": "W1", "ordered_qty": 12, "received_qty": 0, "expected_receipt_date": "2026-12-24", "status": "OPEN"},
    ])

    accepted, rejected = validate_open_purchase_orders(frame)
    reason_counts = rejected["reject_reason"].value_counts().to_dict()

    assert accepted["purchase_order_id"].tolist() == ["PO-OK"]
    assert str(accepted["line_number"].dtype) == "int64"
    assert reason_counts["missing_purchase_order_id"] == 1
    assert reason_counts["invalid_line_number"] == 1
    assert reason_counts["invalid_ordered_qty"] == 1
    assert reason_counts["received_exceeds_ordered"] == 1
    assert reason_counts["invalid_expected_receipt_date"] == 1
    assert reason_counts["invalid_order_status"] == 1
    assert reason_counts["duplicate_purchase_order_line"] == 2
