import pandas as pd
import pytest
from smartstock.metrics import add_sales_metrics, calculate_turnover

def test_gross_profit_and_margin():
    df=pd.DataFrame({"date":["2026-01-01"],"revenue":[1000.0],"cost":[650.0]})
    result=add_sales_metrics(df)
    assert result.loc[0,"gross_profit"]==350
    assert result.loc[0,"gross_margin"]==pytest.approx(.35)

def test_turnover_and_dio():
    result=calculate_turnover(1200,600,30)
    assert result["inventory_turnover"]==pytest.approx(2)
    assert result["dio_days"]==pytest.approx(15)

def test_invalid_days():
    with pytest.raises(ValueError): calculate_turnover(10,5,0)
