import pandas as pd
import pytest
from smartstock.scenarios import run_procurement_scenarios

def test_scenarios_increase_need_and_value_under_stress():
    replenishment = pd.DataFrame([{'product_id':'A','warehouse_id':'W1','product_name':'A','current_stock':2,'snapshot_date':'2026-01-01','suggested_order_qty':7,'lead_time_days':4,'avg_daily_demand':1,'daily_demand_std':0}])
    terms = pd.DataFrame([{'supplier_id':'S1','product_id':'A','min_order_qty':1,'pack_multiple':1,'unit_cost':10,'lead_time_days':4,'active':True}])
    orders = pd.DataFrame(columns=['purchase_order_id','line_number','supplier_id','product_id','warehouse_id','ordered_qty','received_qty','expected_receipt_date','status'])
    scenarios = [
        {'scenario':'base','demand_factor':1,'lead_time_factor':1,'unit_cost_factor':1},
        {'scenario':'stress','demand_factor':1.2,'lead_time_factor':1.25,'unit_cost_factor':1.1},
    ]
    result = run_procurement_scenarios(replenishment,terms,orders,budget=1000,scenarios=scenarios).set_index('scenario')
    assert result.loc['stress','order_quantity'] > result.loc['base','order_quantity']
    assert result.loc['stress','budgeted_order_value'] > result.loc['base','budgeted_order_value']

def test_scenario_multipliers_must_be_positive():
    replenishment = pd.DataFrame(columns=['product_id','warehouse_id','current_stock','snapshot_date','suggested_order_qty','lead_time_days','avg_daily_demand','daily_demand_std'])
    terms = pd.DataFrame(columns=['supplier_id','product_id','min_order_qty','pack_multiple','unit_cost','lead_time_days','active'])
    orders = pd.DataFrame(columns=['purchase_order_id','line_number','supplier_id','product_id','warehouse_id','ordered_qty','received_qty','expected_receipt_date','status'])
    with pytest.raises(ValueError, match='multipliers'):
        run_procurement_scenarios(replenishment,terms,orders,scenarios=[{'scenario':'bad','demand_factor':0,'lead_time_factor':1,'unit_cost_factor':1}])