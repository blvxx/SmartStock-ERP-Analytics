import pytest
from smartstock.inventory import calculate_safety_stock, calculate_reorder_point, replenishment_recommendation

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
