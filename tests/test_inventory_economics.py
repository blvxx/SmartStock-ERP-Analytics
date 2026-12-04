import pandas as pd
import pytest

from smartstock.inventory_economics import build_inventory_economics


def _inputs(stock=100, unit_cost=10, daily_sales=1):
    inventory = pd.DataFrame([{
        "snapshot_date": "2026-12-01",
        "product_id": "P1",
        "warehouse_id": "W1",
        "stock_quantity": stock,
        "unit_cost": unit_cost,
    }])
    sales = pd.DataFrame([{
        "date": date,
        "product_id": "P1",
        "warehouse_id": "W1",
        "quantity": daily_sales,
        "revenue": daily_sales * 20,
        "cost": daily_sales * 10,
        "operation_type": "SALE",
    } for date in pd.date_range("2026-11-02", periods=30, freq="D")])
    products = pd.DataFrame([{
        "product_id": "P1",
        "product_name": "Widget",
        "category": "A",
        "unit_cost": unit_cost,
    }])
    return inventory, sales, products


def test_inventory_economics_calculates_working_capital_and_excess():
    inventory, sales, products = _inputs(stock=100, unit_cost=10, daily_sales=1)
    result = build_inventory_economics(inventory, sales, products)
    row = result.iloc[0]
    assert row["inventory_value"] == 1000
    assert row["avg_daily_demand"] == pytest.approx(1)
    assert row["days_of_cover"] == pytest.approx(100)
    assert row["target_stock_units"] == pytest.approx(30)
    assert row["excess_stock_units"] == pytest.approx(70)
    assert row["excess_stock_value"] == pytest.approx(700)
    assert row["shortage_value"] == 0
    assert row["annual_holding_cost_estimate"] == pytest.approx(250)
    assert row["stockout_exposure_value"] == 0


def test_inventory_economics_estimates_shortage_and_margin_exposure():
    inventory, sales, products = _inputs(stock=10, unit_cost=10, daily_sales=1)
    result = build_inventory_economics(inventory, sales, products)
    row = result.iloc[0]
    assert row["shortage_units"] == pytest.approx(20)
    assert row["shortage_value"] == pytest.approx(200)
    assert row["excess_stock_value"] == 0
    assert row["stockout_exposure_value"] == pytest.approx(70)


def test_returns_do_not_reduce_gross_demand():
    inventory, sales, products = _inputs(stock=10, unit_cost=10, daily_sales=1)
    sales.loc[0, ["quantity", "revenue", "cost", "operation_type"]] = [-100, -2000, -1000, "RETURN"]
    result = build_inventory_economics(inventory, sales, products)
    assert result.iloc[0]["avg_daily_demand"] == pytest.approx(29 / 30)


def test_zero_demand_has_no_fabricated_days_cover_or_stockout_exposure():
    inventory, sales, products = _inputs(stock=50, unit_cost=10, daily_sales=0)
    result = build_inventory_economics(inventory, sales, products)
    row = result.iloc[0]
    assert pd.isna(row["days_of_cover"])
    assert row["excess_stock_value"] == 500
    assert row["stockout_exposure_value"] == 0


def test_empty_inventory_returns_stable_schema():
    result = build_inventory_economics(pd.DataFrame(), pd.DataFrame(), pd.DataFrame())
    assert result.empty
    assert "inventory_value" in result.columns
    assert "stockout_exposure_value" in result.columns


@pytest.mark.parametrize("kwargs", [
    {"target_cover_days": 0},
    {"stockout_exposure_days": 0},
    {"holding_cost_rate": -0.1},
    {"holding_cost_rate": 1.1},
])
def test_invalid_economic_assumptions_are_rejected(kwargs):
    inventory, sales, products = _inputs()
    with pytest.raises(ValueError):
        build_inventory_economics(inventory, sales, products, **kwargs)
