from __future__ import annotations

import numpy as np
import pandas as pd

SALES_REQUIRED = {
    "source_document_id", "source_line_number", "date", "product_id",
    "warehouse_id", "quantity", "revenue", "cost", "operation_type",
}
PRODUCT_REQUIRED = {"product_id", "product_name", "category", "unit", "unit_cost", "lead_time_days"}
WAREHOUSE_REQUIRED = {"warehouse_id", "warehouse_name"}
INVENTORY_REQUIRED = {"snapshot_date", "product_id", "warehouse_id", "stock_quantity", "unit_cost"}


def _append_reason(reasons: pd.Series, mask: pd.Series, label: str) -> None:
    if mask.any():
        reasons.loc[mask] = reasons.loc[mask].where(
            reasons.loc[mask].eq(""), reasons.loc[mask] + ";"
        ) + label


def _validate_required(df: pd.DataFrame, required: set[str], entity: str) -> None:
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing {entity} columns: {sorted(missing)}")


def _finish_validation(data: pd.DataFrame, reasons: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    accepted = data.loc[reasons.eq("")].copy()
    rejected = data.loc[reasons.ne("")].copy()
    rejected["reject_reason"] = reasons.loc[reasons.ne("")].to_numpy()
    return accepted, rejected


def validate_sales(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    _validate_required(df, SALES_REQUIRED, "sales")
    data = df.copy()
    data["date"] = pd.to_datetime(data["date"], errors="coerce")
    for col in ("source_line_number", "quantity", "revenue", "cost"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    for col in ("product_id", "warehouse_id", "source_document_id", "operation_type"):
        data[col] = data[col].astype("string").str.strip()
    data["operation_type"] = data["operation_type"].str.upper()

    reasons = pd.Series("", index=data.index, dtype="string")
    _append_reason(reasons, data["date"].isna(), "invalid_date")
    _append_reason(reasons, data["source_document_id"].isna() | data["source_document_id"].eq(""), "missing_source_document_id")
    _append_reason(
        reasons,
        data["source_line_number"].isna()
        | data["source_line_number"].le(0)
        | data["source_line_number"].mod(1).ne(0),
        "invalid_source_line_number",
    )
    _append_reason(reasons, data["product_id"].isna() | data["product_id"].eq(""), "missing_product_id")
    _append_reason(reasons, data["warehouse_id"].isna() | data["warehouse_id"].eq(""), "missing_warehouse_id")
    numeric = data[["quantity", "revenue", "cost"]].to_numpy(dtype=float)
    finite = pd.Series(np.isfinite(numeric).all(axis=1), index=data.index)
    _append_reason(reasons, ~finite, "invalid_numeric")
    _append_reason(reasons, data["quantity"].eq(0), "zero_quantity")
    _append_reason(reasons, ~data["operation_type"].isin(["SALE", "RETURN"]), "invalid_operation_type")
    duplicate = data.duplicated(["source_document_id", "source_line_number"], keep="first")
    _append_reason(reasons, duplicate, "duplicate_source_key")

    accepted, rejected = _finish_validation(data, reasons)
    sale_mismatch = accepted["operation_type"].eq("SALE") & (
        accepted["quantity"].lt(0) | accepted["revenue"].lt(0) | accepted["cost"].lt(0)
    )
    return_mismatch = accepted["operation_type"].eq("RETURN") & (
        accepted["quantity"].gt(0) | accepted["revenue"].gt(0) | accepted["cost"].gt(0)
    )
    sign_mismatch = sale_mismatch | return_mismatch
    if sign_mismatch.any():
        extra = accepted.loc[sign_mismatch].copy()
        extra["reject_reason"] = "operation_sign_mismatch"
        rejected = pd.concat([rejected, extra], ignore_index=True)
        accepted = accepted.loc[~sign_mismatch].copy()
    # The source contract defines a positive integer line number; normalize its
    # dtype before binding it to the database's integer primary-key column.
    accepted["source_line_number"] = accepted["source_line_number"].astype("int64")
    return accepted, rejected


def validate_products(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    _validate_required(df, PRODUCT_REQUIRED, "products")
    data = df.copy()
    for col in ("product_id", "product_name", "category", "unit"):
        data[col] = data[col].astype("string").str.strip()
    for col in ("unit_cost", "lead_time_days"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    reasons = pd.Series("", index=data.index, dtype="string")
    _append_reason(reasons, data["product_id"].isna() | data["product_id"].eq(""), "missing_product_id")
    _append_reason(reasons, data["product_name"].isna() | data["product_name"].eq(""), "missing_product_name")
    _append_reason(reasons, data["category"].isna() | data["category"].eq(""), "missing_product_category")
    _append_reason(reasons, data["unit"].isna() | data["unit"].eq(""), "missing_product_unit")
    _append_reason(reasons, data["unit_cost"].isna() | ~np.isfinite(data["unit_cost"].to_numpy(dtype=float)), "invalid_unit_cost")
    _append_reason(reasons, data["unit_cost"].lt(0), "negative_unit_cost")
    _append_reason(reasons, data["lead_time_days"].isna() | ~np.isfinite(data["lead_time_days"].to_numpy(dtype=float)), "invalid_lead_time")
    _append_reason(reasons, data["lead_time_days"].lt(0) | data["lead_time_days"].mod(1).ne(0), "invalid_lead_time")
    _append_reason(reasons, data.duplicated(["product_id"], keep="first"), "duplicate_product_id")
    return _finish_validation(data, reasons)


def validate_warehouses(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    _validate_required(df, WAREHOUSE_REQUIRED, "warehouses")
    data = df.copy()
    for col in ("warehouse_id", "warehouse_name"):
        data[col] = data[col].astype("string").str.strip()
    reasons = pd.Series("", index=data.index, dtype="string")
    _append_reason(reasons, data["warehouse_id"].isna() | data["warehouse_id"].eq(""), "missing_warehouse_id")
    _append_reason(reasons, data["warehouse_name"].isna() | data["warehouse_name"].eq(""), "missing_warehouse_name")
    _append_reason(reasons, data.duplicated(["warehouse_id"], keep="first"), "duplicate_warehouse_id")
    return _finish_validation(data, reasons)


def validate_inventory(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    _validate_required(df, INVENTORY_REQUIRED, "inventory")
    data = df.copy()
    data["snapshot_date"] = pd.to_datetime(data["snapshot_date"], errors="coerce")
    for col in ("product_id", "warehouse_id"):
        data[col] = data[col].astype("string").str.strip()
    for col in ("stock_quantity", "unit_cost"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    reasons = pd.Series("", index=data.index, dtype="string")
    _append_reason(reasons, data["snapshot_date"].isna(), "invalid_snapshot_date")
    _append_reason(reasons, data["product_id"].isna() | data["product_id"].eq(""), "missing_product_id")
    _append_reason(reasons, data["warehouse_id"].isna() | data["warehouse_id"].eq(""), "missing_warehouse_id")
    numeric = data[["stock_quantity", "unit_cost"]].to_numpy(dtype=float)
    _append_reason(reasons, ~pd.Series(np.isfinite(numeric).all(axis=1), index=data.index), "invalid_numeric")
    _append_reason(reasons, data["stock_quantity"].lt(0), "negative_stock")
    _append_reason(reasons, data["unit_cost"].lt(0), "negative_unit_cost")
    duplicate = data.duplicated(["snapshot_date", "product_id", "warehouse_id"], keep="first")
    _append_reason(reasons, duplicate, "duplicate_inventory_key")
    return _finish_validation(data, reasons)


def validate_references(sales: pd.DataFrame, products: pd.DataFrame, warehouses: pd.DataFrame) -> pd.DataFrame:
    bad_product = ~sales["product_id"].isin(products["product_id"])
    bad_warehouse = ~sales["warehouse_id"].isin(warehouses["warehouse_id"])
    issues = sales.loc[bad_product | bad_warehouse].copy()
    if not issues.empty:
        issues["reject_reason"] = ""
        issues.loc[bad_product.loc[issues.index], "reject_reason"] += "unknown_product;"
        issues.loc[bad_warehouse.loc[issues.index], "reject_reason"] += "unknown_warehouse;"
    return issues


def validate_inventory_references(
    inventory: pd.DataFrame, products: pd.DataFrame, warehouses: pd.DataFrame
) -> pd.DataFrame:
    bad_product = ~inventory["product_id"].isin(products["product_id"])
    bad_warehouse = ~inventory["warehouse_id"].isin(warehouses["warehouse_id"])
    issues = inventory.loc[bad_product | bad_warehouse].copy()
    if not issues.empty:
        issues["reject_reason"] = ""
        issues.loc[bad_product.loc[issues.index], "reject_reason"] += "unknown_product;"
        issues.loc[bad_warehouse.loc[issues.index], "reject_reason"] += "unknown_warehouse;"
    return issues



SUPPLIER_TERMS_REQUIRED = {
    "supplier_id", "product_id", "min_order_qty", "pack_multiple",
    "unit_cost", "lead_time_days", "active",
}
OPEN_PURCHASE_ORDERS_REQUIRED = {
    "purchase_order_id", "line_number", "supplier_id", "product_id",
    "warehouse_id", "ordered_qty", "received_qty",
    "expected_receipt_date", "status",
}


def _optional_source_row_numbers(data: pd.DataFrame) -> pd.DataFrame:
    """Attach the physical CSV data row number to each optional source record."""
    result = data.copy()
    if "source_row_number" not in result.columns:
        result.insert(0, "source_row_number", np.arange(2, len(result) + 2, dtype="int64"))
    return result


def validate_supplier_terms(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate optional supplier terms row by row instead of failing the whole file."""
    _validate_required(df, SUPPLIER_TERMS_REQUIRED, "supplier terms")
    data = _optional_source_row_numbers(df)
    for col in ("supplier_id", "product_id"):
        data[col] = data[col].astype("string").str.strip()

    reasons = pd.Series("", index=data.index, dtype="string")
    _append_reason(reasons, data["supplier_id"].isna() | data["supplier_id"].eq(""), "missing_supplier_id")
    _append_reason(reasons, data["product_id"].isna() | data["product_id"].eq(""), "missing_product_id")

    for col in ("min_order_qty", "pack_multiple", "unit_cost", "lead_time_days"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
        finite = pd.Series(np.isfinite(data[col].to_numpy(dtype=float)), index=data.index)
        _append_reason(reasons, data[col].isna() | ~finite, f"invalid_{col}")

    _append_reason(reasons, data["min_order_qty"].lt(0), "negative_min_order_qty")
    _append_reason(
        reasons,
        data["pack_multiple"].le(0) | data["pack_multiple"].mod(1).ne(0),
        "invalid_pack_multiple",
    )
    _append_reason(reasons, data["unit_cost"].lt(0), "negative_unit_cost")
    _append_reason(reasons, data["lead_time_days"].lt(0), "negative_lead_time_days")

    active_values = data["active"].astype("string").str.strip().str.lower()
    active_map = {
        "true": True, "1": True, "yes": True, "y": True,
        "false": False, "0": False, "no": False, "n": False,
    }
    data["active"] = active_values.map(active_map).astype("boolean")
    _append_reason(reasons, data["active"].isna(), "invalid_active_flag")
    duplicate_key = data.duplicated(["supplier_id", "product_id"], keep=False)
    _append_reason(reasons, duplicate_key, "duplicate_supplier_product_key")
    return _finish_validation(data, reasons)


def validate_open_purchase_orders(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate optional PO lines independently, preserving valid lines for planning."""
    _validate_required(df, OPEN_PURCHASE_ORDERS_REQUIRED, "open purchase orders")
    data = _optional_source_row_numbers(df)
    for col in ("purchase_order_id", "supplier_id", "product_id", "warehouse_id"):
        data[col] = data[col].astype("string").str.strip()
    data["status"] = data["status"].astype("string").str.strip().str.upper()
    data["expected_receipt_date"] = pd.to_datetime(data["expected_receipt_date"], errors="coerce")
    for col in ("line_number", "ordered_qty", "received_qty"):
        data[col] = pd.to_numeric(data[col], errors="coerce")

    reasons = pd.Series("", index=data.index, dtype="string")
    for col in ("purchase_order_id", "supplier_id", "product_id", "warehouse_id"):
        _append_reason(reasons, data[col].isna() | data[col].eq(""), f"missing_{col}")

    finite_line = pd.Series(np.isfinite(data["line_number"].to_numpy(dtype=float)), index=data.index)
    _append_reason(
        reasons,
        data["line_number"].isna()
        | ~finite_line
        | data["line_number"].le(0)
        | data["line_number"].mod(1).ne(0),
        "invalid_line_number",
    )
    for col in ("ordered_qty", "received_qty"):
        finite = pd.Series(np.isfinite(data[col].to_numpy(dtype=float)), index=data.index)
        _append_reason(reasons, data[col].isna() | ~finite, f"invalid_{col}")
        _append_reason(reasons, data[col].lt(0), f"negative_{col}")
    _append_reason(reasons, data["received_qty"].gt(data["ordered_qty"]), "received_exceeds_ordered")
    _append_reason(reasons, data["expected_receipt_date"].isna(), "invalid_expected_receipt_date")
    _append_reason(
        reasons,
        ~data["status"].isin({"OPEN", "PARTIAL", "CLOSED", "CANCELLED"}),
        "invalid_order_status",
    )
    duplicate_key = data.duplicated(["purchase_order_id", "line_number"], keep=False)
    _append_reason(reasons, duplicate_key, "duplicate_purchase_order_line")

    accepted, rejected = _finish_validation(data, reasons)
    accepted["line_number"] = accepted["line_number"].astype("int64")
    return accepted, rejected
