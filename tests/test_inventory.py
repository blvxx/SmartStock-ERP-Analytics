import pandas as pd
import pytest
from smartstock.inventory import calculate_safety_stock,calculate_reorder_point,replenishment_recommendation,build_replenishment

def test_reorder_point():
    assert calculate_reorder_point(10,5,20)==70

def test_safety_stock():
    assert calculate_safety_stock(2,9,1.65)==pytest.approx(9.9)

def test_recommendation_flags_risk():
    result=replenishment_recommendation(40,10,5,2,target_cover_days=14)
    assert result["stockout_risk"] is True
    assert result["suggested_order_qty"]>0

def test_negative_stock_rejected():
    with pytest.raises(ValueError): replenishment_recommendation(-1,2,3,1)

def test_build_replenishment_uses_latest_stock_and_daily_calendar():
    inventory=pd.DataFrame([
      {"snapshot_date":"2026-01-01","product_id":"P1","warehouse_id":"W1","stock_quantity":20,"unit_cost":10},
      {"snapshot_date":"2026-01-02","product_id":"P1","warehouse_id":"W1","stock_quantity":5,"unit_cost":10},
    ])
    sales=pd.DataFrame([
      {"date":"2026-01-01","product_id":"P1","warehouse_id":"W1","quantity":10},
    ])
    products=pd.DataFrame([{"product_id":"P1","product_name":"Товар 1","category":"A","lead_time_days":2}])
    result=build_replenishment(inventory,sales,products)
    assert result.loc[0,"current_stock"]==5
    assert result.loc[0,"stockout_risk"] is True or bool(result.loc[0,"stockout_risk"])
    assert result.loc[0,"suggested_order_qty"]>0


def test_empty_inventory_returns_a_stable_schema():
    import pandas as pd
    from smartstock.inventory import build_replenishment, REPLENISHMENT_COLUMNS

    result = build_replenishment(
        pd.DataFrame(columns=["snapshot_date", "product_id", "warehouse_id", "stock_quantity", "unit_cost"]),
        pd.DataFrame(),
        pd.DataFrame(columns=["product_id", "product_name", "category", "lead_time_days"]),
    )
    assert result.empty
    assert result.columns.tolist() == REPLENISHMENT_COLUMNS


def test_returns_do_not_reduce_gross_demand_for_replenishment():
    import pandas as pd
    from smartstock.inventory import build_replenishment

    inventory = pd.DataFrame([{
        "snapshot_date": "2026-01-01",
        "product_id": "P1",
        "warehouse_id": "W1",
        "stock_quantity": 100,
        "unit_cost": 10,
    }])
    sales = pd.DataFrame([
        {"date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 10, "operation_type": "SALE"},
        {"date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": -5, "operation_type": "RETURN"},
    ])
    products = pd.DataFrame([{
        "product_id": "P1", "product_name": "Товар", "category": "Категория", "lead_time_days": 5,
    }])
    result = build_replenishment(inventory, sales, products)
    assert result.iloc[0]["avg_daily_demand"] == 10
