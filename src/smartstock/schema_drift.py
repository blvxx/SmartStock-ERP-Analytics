"""Privacy-safe source schema drift inspection for synthetic 1C-style CSV extracts."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd
from pandas.api import types as ptypes


SCHEMA_CONTRACT_VERSION = 1

# The type contract describes the semantic input expected by the ETL validators.
# Additive columns are reported but remain unconsumed until deliberately mapped.
SOURCE_SCHEMAS: dict[str, dict[str, str]] = {
    "sales.csv": {
        "source_document_id": "string",
        "source_line_number": "integer",
        "date": "date",
        "product_id": "string",
        "warehouse_id": "string",
        "quantity": "number",
        "revenue": "number",
        "cost": "number",
        "operation_type": "string",
    },
    "products.csv": {
        "product_id": "string",
        "product_name": "string",
        "category": "string",
        "unit": "string",
        "unit_cost": "number",
        "lead_time_days": "integer",
    },
    "warehouses.csv": {
        "warehouse_id": "string",
        "warehouse_name": "string",
    },
    "inventory.csv": {
        "snapshot_date": "date",
        "product_id": "string",
        "warehouse_id": "string",
        "stock_quantity": "number",
        "unit_cost": "number",
    },
    "supplier_terms.csv": {
        "supplier_id": "string",
        "product_id": "string",
        "min_order_qty": "number",
        "pack_multiple": "integer",
        "unit_cost": "number",
        "lead_time_days": "number",
        "active": "boolean",
    },
    "open_purchase_orders.csv": {
        "purchase_order_id": "string",
        "line_number": "integer",
        "supplier_id": "string",
        "product_id": "string",
        "warehouse_id": "string",
        "ordered_qty": "number",
        "received_qty": "number",
        "expected_receipt_date": "date",
        "status": "string",
    },
}

_BOOLEAN_TOKENS = {"true", "false", "1", "0", "yes", "no", "y", "n"}


def _non_empty(series: pd.Series) -> pd.Series:
    values = series.dropna()
    if ptypes.is_object_dtype(values.dtype) or ptypes.is_string_dtype(values.dtype):
        values = values.loc[values.astype("string").str.strip().ne("")]
    return values


def _observed_type(series: pd.Series, expected_type: str) -> str:
    values = _non_empty(series)
    if values.empty:
        return "empty"

    if expected_type == "date":
        parsed = pd.to_datetime(values, errors="coerce", utc=False)
        if parsed.notna().all():
            return "date"

    if expected_type in {"number", "integer"}:
        parsed = pd.to_numeric(values, errors="coerce")
        if parsed.notna().all():
            numeric = parsed.astype("float64")
            if expected_type == "integer" and numeric.mod(1).eq(0).all():
                return "integer"
            if ptypes.is_integer_dtype(parsed.dtype):
                return "integer"
            return "number"

    if expected_type == "boolean":
        if ptypes.is_bool_dtype(values.dtype):
            return "boolean"
        tokens = values.astype("string").str.strip().str.casefold()
        if tokens.isin(_BOOLEAN_TOKENS).all():
            return "boolean"

    if ptypes.is_bool_dtype(values.dtype):
        return "boolean"
    if ptypes.is_integer_dtype(values.dtype):
        return "integer"
    if ptypes.is_numeric_dtype(values.dtype):
        return "number"
    if ptypes.is_datetime64_any_dtype(values.dtype):
        return "date"

    sample = values.head(1000)
    if sample.map(lambda value: isinstance(value, str)).all():
        return "string"
    return "mixed"


def project_source_columns(filename: str, frame: pd.DataFrame) -> pd.DataFrame:
    """Keep only contract-owned columns for versioned analytical tables.

    The immutable source-batch archive remains the complete record of the CSV,
    including additive columns. This projection prevents an unreviewed source
    addition from being inserted into a fixed database table.
    """
    contract = SOURCE_SCHEMAS.get(filename)
    if contract is None:
        raise ValueError(f"No source schema contract is defined for {filename!r}")
    columns = [column for column in contract if column in frame.columns]
    return frame.loc[:, columns].copy()


def inspect_source_schema(frames: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    """Compare loaded source frames with the versioned input contract.

    The report intentionally contains column names and type labels only. No source
    cell values, product identifiers, or sample values are retained.
    """
    files: dict[str, dict[str, Any]] = {}
    totals = {
        "files_checked": 0,
        "missing_required_columns": 0,
        "optional_additions": 0,
        "type_changes": 0,
    }

    for filename in sorted(frames):
        if filename not in SOURCE_SCHEMAS:
            continue
        frame = frames[filename]
        expected = SOURCE_SCHEMAS[filename]
        actual_columns = [str(column) for column in frame.columns]
        actual_set = set(actual_columns)
        expected_set = set(expected)

        missing = sorted(expected_set - actual_set)
        additions = sorted(actual_set - expected_set)
        type_changes: list[dict[str, str]] = []
        for column, expected_type in expected.items():
            if column not in actual_set:
                continue
            observed_type = _observed_type(frame[column], expected_type)
            if observed_type not in {"empty", expected_type}:
                # A floating representation with integral values is compatible
                # with a numeric field, but not with a declared integer key.
                if expected_type == "number" and observed_type == "integer":
                    continue
                type_changes.append({
                    "column": column,
                    "expected_type": expected_type,
                    "observed_type": observed_type,
                })

        if missing or type_changes:
            status = "drift"
        elif additions:
            status = "additive"
        else:
            status = "matched"

        files[filename] = {
            "status": status,
            "missing_required_columns": missing,
            "optional_additions": additions[:100],
            "additional_columns_omitted": max(0, len(additions) - 100),
            "type_changes": type_changes,
        }
        totals["files_checked"] += 1
        totals["missing_required_columns"] += len(missing)
        totals["optional_additions"] += len(additions)
        totals["type_changes"] += len(type_changes)

    return {
        "contract_version": SCHEMA_CONTRACT_VERSION,
        "files": files,
        "summary": totals,
    }
