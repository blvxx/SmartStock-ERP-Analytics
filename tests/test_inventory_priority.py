import pandas as pd
import pytest
from smartstock.inventory_priority import build_inventory_priority

def _sales():
    return pd.DataFrame([
        {'date':'2026-01-01','product_id':'A','quantity':10,'revenue':1000,'gross_profit':500,'operation_type':'SALE'},
        {'date':'2026-02-01','product_id':'A','quantity':10,'revenue':1000,'gross_profit':500,'operation_type':'SALE'},
        {'date':'2026-01-01','product_id':'B','quantity':2,'revenue':100,'gross_profit':10,'operation_type':'SALE'},
        {'date':'2026-02-01','product_id':'B','quantity':2,'revenue':100,'gross_profit':10,'operation_type':'SALE'},
        {'date':'2026-02-02','product_id':'A','quantity':-10,'revenue':-1000,'gross_profit':-500,'operation_type':'RETURN'},
    ])

def _economics():
    return pd.DataFrame([
        {'product_id':'A','inventory_value':100,'excess_stock_value':0,'shortage_value':50,'stockout_exposure_value':25},
        {'product_id':'B','inventory_value':500,'excess_stock_value':300,'shortage_value':0,'stockout_exposure_value':0},
        {'product_id':'C','inventory_value':10,'excess_stock_value':0,'shortage_value':10,'stockout_exposure_value':5},
    ])

def test_priority_combines_commercial_value_and_stock_risk():
    result = build_inventory_priority(_sales(), _economics()).set_index('product_id')
    assert result.loc['A', 'revenue_abc'] == 'A'
    assert result.loc['A', 'priority'] == 'P1'
    assert result.loc['B', 'priority'] == 'P3'
    assert result.loc['C', 'priority'] == 'P3'

def test_returns_do_not_reduce_commercial_priority():
    result = build_inventory_priority(_sales(), _economics()).set_index('product_id')
    assert result.loc['A', 'revenue'] == 2000
    assert result.loc['A', 'gross_profit'] == 1000

def test_empty_sales_keeps_inventory_only_skus():
    result = build_inventory_priority(_sales().iloc[0:0], _economics())
    assert set(result['product_id']) == {'A', 'B', 'C'}
    assert result['priority'].notna().all()

def test_missing_required_columns_fail_clearly():
    with pytest.raises(ValueError, match='Missing sales columns'):
        build_inventory_priority(pd.DataFrame(), _economics())