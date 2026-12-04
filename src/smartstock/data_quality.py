from __future__ import annotations

import numpy as np
import pandas as pd

SALES_REQUIRED = {
    "source_document_id", "source_line_number", "date", "product_id",
    "warehouse_id", "quantity", "revenue", "cost", "operation_type",
}


def _append_reason(reasons: pd.Series, mask: pd.Series, label: str) -> None:
    if mask.any():
        reasons.loc[mask] = reasons.loc[mask].where(
            reasons.loc[mask].eq(""), reasons.loc[mask] + ";"
        ) + label


def validate_sales(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    missing = SALES_REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"Missing sales columns: {sorted(missing)}")

    data = df.copy()
    data["date"] = pd.to_datetime(data["date"], errors="coerce")
    for col in ("source_line_number", "quantity", "revenue", "cost"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    for col in ("product_id", "warehouse_id", "source_document_id", "operation_type"):
        data[col] = data[col].astype("string").str.strip()
    data["operation_type"] = data["operation_type"].str.upper()

    reasons = pd.Series("", index=data.index, dtype="string")
    _append_reason(reasons, data["date"].isna(), "invalid_date")
    _append_reason(
        reasons,
        data["source_document_id"].isna() | data["source_document_id"].eq(""),
        "missing_source_document_id",
    )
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
    _append_reason(
        reasons,
        ~data["operation_type"].isin(["SALE", "RETURN"]),
        "invalid_operation_type",
    )

    duplicate = data.duplicated(["source_document_id", "source_line_number"], keep="first")
    _append_reason(reasons, duplicate, "duplicate_source_key")

    accepted_mask = reasons.eq("")
    accepted = data.loc[accepted_mask].copy()
    # Sign conventions are checked for the full financial row, not just quantity.
    sale_mismatch = (
        accepted["operation_type"].eq("SALE")
        & (
            accepted["quantity"].lt(0)
            | accepted["revenue"].lt(0)
            | accepted["cost"].lt(0)
        )
    )
    return_mismatch = (
        accepted["operation_type"].eq("RETURN")
        & (
            accepted["quantity"].gt(0)
            | accepted["revenue"].gt(0)
            | accepted["cost"].gt(0)
        )
    )
    sign_mismatch = sale_mismatch | return_mismatch
    rejected = data.loc[~accepted_mask].copy()
    if sign_mismatch.any():
        extra = accepted.loc[sign_mismatch].copy()
        extra["reject_reason"] = "operation_sign_mismatch"
        rejected = pd.concat([rejected, extra], ignore_index=True)
        accepted = accepted.loc[~sign_mismatch].copy()
    rejected["reject_reason"] = rejected.get(
        "reject_reason", pd.Series(index=rejected.index, dtype="string")
    ).fillna("")
    if (~accepted_mask).any():
        rejected.loc[rejected["reject_reason"].eq(""), "reject_reason"] = reasons.loc[
            rejected.index.intersection(reasons.index)
        ]
    return accepted, rejected


def validate_references(
    sales: pd.DataFrame, products: pd.DataFrame, warehouses: pd.DataFrame
) -> pd.DataFrame:
    bad_product = ~sales["product_id"].isin(products["product_id"])
    bad_warehouse = ~sales["warehouse_id"].isin(warehouses["warehouse_id"])
    issues = sales.loc[bad_product | bad_warehouse].copy()
    if not issues.empty:
        issues["reject_reason"] = ""
        issues.loc[bad_product.loc[issues.index], "reject_reason"] += "unknown_product;"
        issues.loc[bad_warehouse.loc[issues.index], "reject_reason"] += "unknown_warehouse;"
    return issues
