from __future__ import annotations
import pandas as pd

SALES_REQUIRED = {"source_document_id", "source_line_number", "date", "product_id", "warehouse_id", "quantity", "revenue", "cost", "operation_type"}

def validate_sales(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    missing = SALES_REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"Missing sales columns: {sorted(missing)}")
    data = df.copy()
    for col in ("date",):
        data[col] = pd.to_datetime(data[col], errors="coerce")
    for col in ("source_line_number", "quantity", "revenue", "cost"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data["product_id"] = data["product_id"].astype("string").str.strip()
    data["warehouse_id"] = data["warehouse_id"].astype("string").str.strip()
    data["source_document_id"] = data["source_document_id"].astype("string").str.strip()
    data["operation_type"] = data["operation_type"].astype("string").str.upper().str.strip()
    reasons = pd.Series("", index=data.index, dtype="string")
    checks = [
        (data["date"].isna(), "invalid_date"),
        (data["product_id"].isna() | data["product_id"].eq(""), "missing_product_id"),
        (data["warehouse_id"].isna() | data["warehouse_id"].eq(""), "missing_warehouse_id"),
        (data["quantity"].isna() | data["revenue"].isna() | data["cost"].isna(), "invalid_numeric"),
        (data["quantity"].eq(0), "zero_quantity"),
        (~data["operation_type"].isin(["SALE", "RETURN"]), "invalid_operation_type"),
    ]
    for mask, label in checks:
        reasons.loc[mask] = reasons.loc[mask].where(reasons.loc[mask].eq(""), reasons.loc[mask] + ";") + label
    duplicate = data.duplicated(["source_document_id", "source_line_number"], keep="first")
    reasons.loc[duplicate] = reasons.loc[duplicate].where(reasons.loc[duplicate].eq(""), reasons.loc[duplicate] + ";") + "duplicate_source_key"
    rejected = data.loc[reasons.ne("")].copy()
    rejected["reject_reason"] = reasons.loc[reasons.ne("")]
    accepted = data.loc[reasons.eq("")].copy()
    # Do not silently drop negative rows: returns must be explicitly typed and signed consistently.
    sign_mismatch = ((accepted["operation_type"] == "SALE") & (accepted["quantity"] < 0)) | ((accepted["operation_type"] == "RETURN") & (accepted["quantity"] > 0))
    if sign_mismatch.any():
        extra = accepted.loc[sign_mismatch].copy()
        extra["reject_reason"] = "operation_sign_mismatch"
        rejected = pd.concat([rejected, extra], ignore_index=True)
        accepted = accepted.loc[~sign_mismatch].copy()
    return accepted, rejected

def validate_references(sales: pd.DataFrame, products: pd.DataFrame, warehouses: pd.DataFrame) -> pd.DataFrame:
    bad_product = ~sales["product_id"].isin(products["product_id"])
    bad_warehouse = ~sales["warehouse_id"].isin(warehouses["warehouse_id"])
    issues = sales.loc[bad_product | bad_warehouse].copy()
    if not issues.empty:
        issues["reject_reason"] = ""
        issues.loc[bad_product.loc[issues.index], "reject_reason"] += "unknown_product;"
        issues.loc[bad_warehouse.loc[issues.index], "reject_reason"] += "unknown_warehouse;"
    return issues
