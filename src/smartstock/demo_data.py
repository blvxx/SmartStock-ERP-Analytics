from __future__ import annotations
from pathlib import Path
import numpy as np
import pandas as pd

def generate_demo_data(output_dir: Path, seed: int = 42, months: int = 12) -> dict[str, pd.DataFrame]:
    """Create reproducible fictional ERP extracts; no real identifiers are used."""
    if months < 2:
        raise ValueError("months must be at least 2 for XYZ analysis")
    rng = np.random.default_rng(seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    products = pd.DataFrame({
        "product_id": [f"P{i:03d}" for i in range(1, 31)],
        "product_name": [f"Товар {i:03d}" for i in range(1, 31)],
        "category": [f"Категория {(i-1)//10+1}" for i in range(1, 31)],
        "unit": ["шт"] * 30,
        "unit_cost": rng.integers(80, 1200, size=30).astype(float),
        "lead_time_days": rng.integers(2, 15, size=30),
    })
    warehouses = pd.DataFrame({
        "warehouse_id": ["W01", "W02", "W03"],
        "warehouse_name": ["Склад Север", "Склад Центр", "Склад Юг"],
    })
    dates = pd.date_range(end=pd.Timestamp.today().normalize(), periods=months * 30, freq="D")
    sales_rows = []
    for day in dates:
        for p in products.itertuples(index=False):
            base = max(1, 14 - int(p.product_id[1:]) // 3)
            qty = int(rng.poisson(base / 5))
            if qty == 0:
                continue
            price = round(float(p.unit_cost) * float(rng.uniform(1.25, 1.8)), 2)
            sales_rows.append({
                "source_document_id": f"D{day:%Y%m%d}{p.product_id}",
                "source_line_number": 1,
                "date": day.date().isoformat(),
                "product_id": p.product_id,
                "warehouse_id": str(rng.choice(warehouses.warehouse_id)),
                "quantity": qty,
                "revenue": round(qty * price, 2),
                "cost": round(qty * float(p.unit_cost), 2),
                "operation_type": "SALE",
            })
    sales = pd.DataFrame(sales_rows)
    # A small number of synthetic customer returns, represented as negative values.
    if len(sales):
        returns = sales.sample(frac=0.01, random_state=seed).copy()
        returns["source_document_id"] = "RET-" + returns["source_document_id"].astype(str)
        returns["quantity"] *= -1
        returns["revenue"] *= -1
        returns["cost"] *= -1
        returns["operation_type"] = "RETURN"
        sales = pd.concat([sales, returns], ignore_index=True)
    inventory_rows = []
    for day in pd.date_range(dates.min(), dates.max(), freq="D"):
        for p in products.itertuples(index=False):
            for w in warehouses.warehouse_id:
                inventory_rows.append({
                    "snapshot_date": day.date().isoformat(),
                    "product_id": p.product_id,
                    "warehouse_id": w,
                    "stock_quantity": int(rng.integers(0, 100)),
                    "unit_cost": float(p.unit_cost),
                })
    inventory = pd.DataFrame(inventory_rows)

    supplier_terms = pd.DataFrame({
        "supplier_id": [f"S{(i % 3) + 1:02d}" for i in range(len(products))],
        "product_id": products["product_id"],
        "min_order_qty": [4 + (i % 3) * 2 for i in range(len(products))],
        "pack_multiple": [2 + (i % 2) * 3 for i in range(len(products))],
        "unit_cost": products["unit_cost"],
        "lead_time_days": products["lead_time_days"],
        "active": True,
    })
    po_rows = []
    for i, product in products.iloc[::4].reset_index(drop=True).iterrows():
        warehouse = str(warehouses.iloc[i % len(warehouses)]["warehouse_id"])
        ordered = int(rng.integers(8, 30))
        received = int(rng.integers(0, ordered + 1))
        po_rows.append({
            "purchase_order_id": f"PO-DEMO-{i + 1:03d}",
            "line_number": 1,
            "supplier_id": supplier_terms.loc[supplier_terms["product_id"].eq(product["product_id"]), "supplier_id"].iloc[0],
            "product_id": product["product_id"],
            "warehouse_id": warehouse,
            "ordered_qty": ordered,
            "received_qty": received,
            "expected_receipt_date": (pd.Timestamp.today().normalize() + pd.Timedelta(days=int(rng.integers(2, 12)))).date().isoformat(),
            "status": "PARTIAL" if received else "OPEN",
        })
    open_purchase_orders = pd.DataFrame(po_rows, columns=[
        "purchase_order_id", "line_number", "supplier_id", "product_id", "warehouse_id",
        "ordered_qty", "received_qty", "expected_receipt_date", "status",
    ])
    products.to_csv(output_dir / "products.csv", index=False)
    warehouses.to_csv(output_dir / "warehouses.csv", index=False)
    sales.to_csv(output_dir / "sales.csv", index=False)
    inventory.to_csv(output_dir / "inventory.csv", index=False)
    supplier_terms.to_csv(output_dir / "supplier_terms.csv", index=False)
    open_purchase_orders.to_csv(output_dir / "open_purchase_orders.csv", index=False)
    return {"products": products, "warehouses": warehouses, "sales": sales, "inventory": inventory, "supplier_terms": supplier_terms, "open_purchase_orders": open_purchase_orders}
