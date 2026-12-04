import pandas as pd
from smartstock.segmentation import calculate_abc, calculate_xyz

def test_abc_assigns_classes():
    df=pd.DataFrame({"product_id":["P1","P2","P3"],"revenue_net":[80,15,5]})
    result=calculate_abc(df)
    assert result.iloc[0]["abc_class"]=="A"
    assert result["abc_class"].notna().all()

def test_xyz_includes_zero_months():
    df=pd.DataFrame({
      "date":pd.to_datetime(["2026-01-01","2026-03-01","2026-01-02","2026-02-02","2026-03-02"]),
      "product_id":["P1","P1","P2","P2","P2"],
      "quantity":[10,10,5,5,5]
    })
    result=calculate_xyz(df).set_index("product_id")
    assert result.loc["P1","xyz_class"]=="Z"
    assert result.loc["P2","xyz_class"]=="X"


def test_returns_do_not_reduce_xyz_gross_demand():
    sales = pd.DataFrame([
        {"date": "2026-01-01", "product_id": "P1", "quantity": 10, "operation_type": "SALE"},
        {"date": "2026-01-01", "product_id": "P1", "quantity": -9, "operation_type": "RETURN"},
        {"date": "2026-02-01", "product_id": "P1", "quantity": 10, "operation_type": "SALE"},
    ])
    result = calculate_xyz(sales)
    assert result.iloc[0]["monthly_mean_demand"] == 10
    assert result.iloc[0]["demand_cv"] == 0
