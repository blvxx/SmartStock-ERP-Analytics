from __future__ import annotations

import json

import pandas as pd

from smartstock.schema_drift import inspect_source_schema


def test_schema_inspection_reports_missing_columns_additions_and_type_changes_privately():
    sales = pd.DataFrame({
        "source_document_id": ["PRIVATE-DOC-IDENTIFIER"],
        "source_line_number": [1],
        "date": ["2026-01-01"],
        "product_id": ["PRIVATE-SKU"],
        "warehouse_id": ["W1"],
        "quantity": [2],
        "revenue": ["not-a-number"],
        "operation_type": ["SALE"],
        "new_export_attribute": ["PRIVATE-CELL-VALUE"],
    })

    report = inspect_source_schema({"sales.csv": sales})
    sales_report = report["files"]["sales.csv"]

    assert report["contract_version"] == 1
    assert sales_report["status"] == "drift"
    assert sales_report["missing_required_columns"] == ["cost"]
    assert sales_report["optional_additions"] == ["new_export_attribute"]
    assert sales_report["type_changes"] == [
        {
            "column": "revenue",
            "expected_type": "number",
            "observed_type": "string",
        }
    ]
    assert report["summary"] == {
        "files_checked": 1,
        "missing_required_columns": 1,
        "optional_additions": 1,
        "type_changes": 1,
    }

    serialized = json.dumps(report, ensure_ascii=False)
    assert "PRIVATE-DOC-IDENTIFIER" not in serialized
    assert "PRIVATE-SKU" not in serialized
    assert "PRIVATE-CELL-VALUE" not in serialized
    assert "not-a-number" not in serialized


def test_schema_inspection_treats_parseable_dates_and_integer_strings_as_compatible():
    sales = pd.DataFrame({
        "source_document_id": ["DOC-1"],
        "source_line_number": ["12"],
        "date": ["2026-12-18T10:30:00Z"],
        "product_id": ["P-1"],
        "warehouse_id": ["W-1"],
        "quantity": ["2.5"],
        "revenue": ["10.00"],
        "cost": ["7.00"],
        "operation_type": ["SALE"],
    })

    report = inspect_source_schema({"sales.csv": sales})

    assert report["files"]["sales.csv"]["status"] == "matched"
    assert report["files"]["sales.csv"]["type_changes"] == []
    assert report["summary"]["type_changes"] == 0


def test_schema_inspection_ignores_absent_optional_source_files():
    report = inspect_source_schema({
        "sales.csv": pd.DataFrame(columns=[
            "source_document_id", "source_line_number", "date", "product_id",
            "warehouse_id", "quantity", "revenue", "cost", "operation_type",
        ]),
    })

    assert set(report["files"]) == {"sales.csv"}
    assert report["files"]["sales.csv"]["status"] == "matched"
