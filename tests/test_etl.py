from pathlib import Path

import pandas as pd

from smartstock.data_quality import validate_sales
from smartstock.demo_data import generate_demo_data


def test_generator_creates_expected_files(tmp_path: Path):
    frames = generate_demo_data(tmp_path, seed=7, months=3)
    assert set(frames) == {"sales", "products", "warehouses", "inventory"}
    assert (tmp_path / "sales.csv").exists()


def test_duplicate_and_return_sign_validation():
    df = pd.DataFrame([
        {"source_document_id": "D1", "source_line_number": 1, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 2, "revenue": 20, "cost": 10, "operation_type": "SALE"},
        {"source_document_id": "D1", "source_line_number": 1, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 2, "revenue": 20, "cost": 10, "operation_type": "SALE"},
        {"source_document_id": "R1", "source_line_number": 1, "date": "2026-01-02", "product_id": "P1", "warehouse_id": "W1", "quantity": -1, "revenue": -10, "cost": -5, "operation_type": "RETURN"},
    ])
    accepted, rejected = validate_sales(df)
    assert len(accepted) == 2 and len(rejected) == 1
    assert set(accepted.operation_type) == {"SALE", "RETURN"}


def test_rejects_bad_source_keys_non_finite_values_and_amount_signs():
    rows = [
        {"source_document_id": "", "source_line_number": 1, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 1, "revenue": 10, "cost": 5, "operation_type": "SALE"},
        {"source_document_id": "D2", "source_line_number": 1.5, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 1, "revenue": 10, "cost": 5, "operation_type": "SALE"},
        {"source_document_id": "D3", "source_line_number": 1, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 1, "revenue": float("inf"), "cost": 5, "operation_type": "SALE"},
        {"source_document_id": "D4", "source_line_number": 1, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 1, "revenue": -10, "cost": 5, "operation_type": "SALE"},
    ]
    accepted, rejected = validate_sales(pd.DataFrame(rows))
    assert accepted.empty
    assert len(rejected) == 4
    assert "missing_source_document_id" in set(rejected.reject_reason)
    assert "invalid_source_line_number" in set(rejected.reject_reason)
    assert "invalid_numeric" in set(rejected.reject_reason)
    assert "operation_sign_mismatch" in set(rejected.reject_reason)


def test_return_with_positive_cost_is_rejected():
    row = {"source_document_id": "R1", "source_line_number": 1, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": -1, "revenue": -10, "cost": 5, "operation_type": "RETURN"}
    accepted, rejected = validate_sales(pd.DataFrame([row]))
    assert accepted.empty
    assert rejected.iloc[0]["reject_reason"] == "operation_sign_mismatch"
