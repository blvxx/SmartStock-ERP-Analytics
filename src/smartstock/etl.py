from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pandas as pd

from .data_quality import (
    validate_inventory, validate_inventory_references, validate_open_purchase_orders,
    validate_products, validate_references, validate_sales, validate_supplier_terms,
    validate_warehouses,
)
from .forecasting import run_forecasting
from .inventory import build_replenishment
from .inventory_economics import build_inventory_economics
from .inventory_priority import build_inventory_priority
from .procurement import build_procurement_plan, TERM_COLUMNS, OPEN_ORDER_COLUMNS
from .schema_drift import inspect_source_schema, project_source_columns
from .reconciliation import build_row_reconciliation
from .metrics import add_sales_metrics
from .segmentation import build_abc_xyz
from .storage import (
    archive_source_files, finish_etl_run, get_engine, load_frames, read_source_file, register_source_batch,
    start_etl_run, upgrade_schema, advance_source_checkpoint, get_source_checkpoint,
    normalize_watermark,
)


def _source_manifest(data_dir: Path, filenames: list[str]) -> list[dict]:
    manifest = []
    for filename in filenames:
        path = data_dir / filename
        if not path.exists():
            manifest.append({"file": filename, "status": "missing"})
            continue
        digest = hashlib.sha256()
        with path.open("rb") as source_file:
            for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
                digest.update(chunk)
        manifest.append({
            "file": filename,
            "status": "present",
            "size_bytes": path.stat().st_size,
            "sha256": digest.hexdigest(),
        })
    return manifest


def _tag_rejects(frame: pd.DataFrame, source_table: str) -> pd.DataFrame:
    if frame.empty:
        result = frame.copy()
        result["source_table"] = pd.Series(dtype="string")
        return result
    result = frame.copy()
    result["source_table"] = source_table
    return result


def _rejection_counts_by_reason(frame: pd.DataFrame) -> dict[str, int]:
    counts: dict[str, int] = {}
    if frame.empty or "reject_reason" not in frame.columns:
        return counts
    for value in frame["reject_reason"].fillna(""):
        for reason in {item.strip() for item in str(value).split(";") if item.strip()}:
            counts[reason] = counts.get(reason, 0) + 1
    return dict(sorted(counts.items()))


def _optional_input_summary(
    source_rows: int,
    accepted_rows: int,
    rejected: pd.DataFrame,
) -> dict:
    return {
        "source_rows": source_rows,
        "accepted_rows": accepted_rows,
        "validation_rejected_rows": len(rejected),
        "rejected_by_reason": _rejection_counts_by_reason(rejected),
    }


def run_etl(
    data_dir: Path,
    database_url: str,
    source_name: str | None = None,
    watermark: str | None = None,
) -> dict:
    required = ["sales.csv", "products.csv", "warehouses.csv", "inventory.csv"]
    optional = ["supplier_terms.csv", "open_purchase_orders.csv"]
    upgrade_schema(database_url)
    engine = get_engine(database_url)
    source_manifest = _source_manifest(data_dir, required + optional)
    normalized_watermark = normalize_watermark(watermark) if watermark is not None else None
    if normalized_watermark is not None and not source_name:
        source_name = "1c_export"
    if source_name is not None and (not source_name.strip() or len(source_name.strip()) > 128):
        engine.dispose()
        raise ValueError("source_name must contain 1-128 non-whitespace characters")
    batch_id, duplicate_delivery = register_source_batch(engine, source_manifest)
    run_id = start_etl_run(
        engine,
        source_manifest,
        source_batch_id=batch_id,
        duplicate_delivery=duplicate_delivery,
        source_name=source_name,
        source_watermark=normalized_watermark,
    )
    schema_drift = None
    reconciliation = None
    try:
        missing = [item["file"] for item in source_manifest if item.get("status") == "missing" and item["file"] in required]
        if missing:
            raise FileNotFoundError(f"Missing input files in {data_dir}: {missing}")
        archived_files, archived_bytes = archive_source_files(
            engine, batch_id, data_dir, source_manifest
        )
        if normalized_watermark is not None:
            current_checkpoint = get_source_checkpoint(engine, source_name)
            if current_checkpoint and current_checkpoint["watermark_value"] > normalized_watermark:
                raise ValueError(
                    f"Watermark regression for {source_name}: "
                    f"current={current_checkpoint['watermark_value']}, requested={normalized_watermark}"
                )

        # Transform the exact archived bytes, not a second read from mutable paths.
        raw_sales = pd.read_csv(io.BytesIO(read_source_file(engine, batch_id, "sales.csv")))
        raw_products = pd.read_csv(io.BytesIO(read_source_file(engine, batch_id, "products.csv")))
        raw_warehouses = pd.read_csv(io.BytesIO(read_source_file(engine, batch_id, "warehouses.csv")))
        raw_inventory = pd.read_csv(io.BytesIO(read_source_file(engine, batch_id, "inventory.csv")))
        present_files = {item["file"] for item in source_manifest if item.get("status") == "present"}
        raw_supplier_terms = (
            pd.read_csv(io.BytesIO(read_source_file(engine, batch_id, "supplier_terms.csv")))
            if "supplier_terms.csv" in present_files else pd.DataFrame(columns=TERM_COLUMNS)
        )
        raw_open_orders = (
            pd.read_csv(io.BytesIO(read_source_file(engine, batch_id, "open_purchase_orders.csv")))
            if "open_purchase_orders.csv" in present_files else pd.DataFrame(columns=OPEN_ORDER_COLUMNS)
        )
        schema_frames = {
            "sales.csv": raw_sales,
            "products.csv": raw_products,
            "warehouses.csv": raw_warehouses,
            "inventory.csv": raw_inventory,
        }
        if "supplier_terms.csv" in present_files:
            schema_frames["supplier_terms.csv"] = raw_supplier_terms
        if "open_purchase_orders.csv" in present_files:
            schema_frames["open_purchase_orders.csv"] = raw_open_orders
        schema_drift = inspect_source_schema(schema_frames)

        # Keep additive source fields in the immutable batch archive and drift
        # report, but only pass contract-owned columns to versioned SQL tables.
        raw_sales = project_source_columns("sales.csv", raw_sales)
        raw_products = project_source_columns("products.csv", raw_products)
        raw_warehouses = project_source_columns("warehouses.csv", raw_warehouses)
        raw_inventory = project_source_columns("inventory.csv", raw_inventory)
        raw_supplier_terms = project_source_columns("supplier_terms.csv", raw_supplier_terms)
        raw_open_orders = project_source_columns("open_purchase_orders.csv", raw_open_orders)

        sales, sales_rejects = validate_sales(raw_sales)
        products, product_rejects = validate_products(raw_products)
        warehouses, warehouse_rejects = validate_warehouses(raw_warehouses)
        inventory, inventory_rejects = validate_inventory(raw_inventory)

        sales_ref_rejects = validate_references(sales, products, warehouses)
        if not sales_ref_rejects.empty:
            sales = sales.drop(index=sales_ref_rejects.index)
        inventory_ref_rejects = validate_inventory_references(inventory, products, warehouses)
        if not inventory_ref_rejects.empty:
            inventory = inventory.drop(index=inventory_ref_rejects.index)

        supplier_terms, supplier_terms_rejects = validate_supplier_terms(raw_supplier_terms)
        open_purchase_orders, open_purchase_order_rejects = validate_open_purchase_orders(raw_open_orders)

        reconciliation = build_row_reconciliation(
            source_rows={
                "sales": len(raw_sales),
                "products": len(raw_products),
                "warehouses": len(raw_warehouses),
                "inventory": len(raw_inventory),
            },
            accepted_rows={
                "sales": len(sales),
                "products": len(products),
                "warehouses": len(warehouses),
                "inventory": len(inventory),
            },
            validation_rejected_rows={
                "sales": len(sales_rejects),
                "products": len(product_rejects),
                "warehouses": len(warehouse_rejects),
                "inventory": len(inventory_rejects),
            },
            reference_rejected_rows={
                "sales": len(sales_ref_rejects),
                "inventory": len(inventory_ref_rejects),
            },
            optional_inputs={
                "supplier_terms.csv": _optional_input_summary(
                    len(raw_supplier_terms), len(supplier_terms), supplier_terms_rejects
                ),
                "open_purchase_orders.csv": _optional_input_summary(
                    len(raw_open_orders), len(open_purchase_orders), open_purchase_order_rejects
                ),
            },
        )

        rejects = pd.concat([
            _tag_rejects(sales_rejects, "sales"),
            _tag_rejects(sales_ref_rejects, "sales"),
            _tag_rejects(product_rejects, "products"),
            _tag_rejects(warehouse_rejects, "warehouses"),
            _tag_rejects(inventory_rejects, "inventory"),
            _tag_rejects(inventory_ref_rejects, "inventory"),
        ], ignore_index=True, sort=False)

        sales = add_sales_metrics(sales)
        abc_xyz = build_abc_xyz(sales) if not sales.empty else pd.DataFrame(columns=["product_id", "abc_xyz"])
        replenishment = build_replenishment(inventory, sales, products)
        inventory_economics = build_inventory_economics(inventory, sales, products)
        inventory_priority = build_inventory_priority(sales, inventory_economics)
        if not open_purchase_orders.empty:
            open_purchase_orders["expected_receipt_date"] = (
                pd.to_datetime(open_purchase_orders["expected_receipt_date"], errors="raise").dt.date
            )
        # Only accepted optional procurement rows reach the planner and versioned
        # SQL tables. The immutable source archive retains every original row.
        supplier_terms_for_plan = supplier_terms.drop(columns=["source_row_number"], errors="ignore")
        open_orders_for_plan = open_purchase_orders.drop(columns=["source_row_number"], errors="ignore")
        procurement_plan = build_procurement_plan(
            replenishment, supplier_terms_for_plan, open_orders_for_plan, inventory_priority
        )
        forecasts, forecast_evaluation = run_forecasting(sales)

        # Persist dated snapshots before current-state marts are replaced. Replaying
        # the same snapshot date updates its row rather than creating duplicates.
        snapshot_dates = replenishment["snapshot_date"].dropna().unique() if not replenishment.empty else []
        if len(snapshot_dates) > 1:
            raise ValueError("A single ETL run must contain exactly one replenishment snapshot date")
        snapshot_date = snapshot_dates[0] if len(snapshot_dates) else None
        replenishment_history = replenishment.copy()
        if not replenishment_history.empty:
            replenishment_history["snapshot_date"] = pd.to_datetime(replenishment_history["snapshot_date"]).dt.date
        procurement_history = procurement_plan.copy()
        if not procurement_history.empty:
            procurement_history["snapshot_date"] = pd.to_datetime(procurement_history["snapshot_date"]).dt.date
        priority_history = inventory_priority.copy()
        if not priority_history.empty and snapshot_date is not None:
            priority_history.insert(0, "snapshot_date", pd.to_datetime(snapshot_date).date() if not hasattr(snapshot_date, "year") else snapshot_date)
        abc_history = abc_xyz.copy()
        if not abc_history.empty and snapshot_date is not None:
            abc_history.insert(0, "snapshot_date", pd.to_datetime(snapshot_date).date() if not hasattr(snapshot_date, "year") else snapshot_date)
        forecast_evaluation_history = forecast_evaluation.copy()
        if not forecast_evaluation_history.empty and snapshot_date is not None:
            forecast_evaluation_history.insert(0, "snapshot_date", pd.to_datetime(snapshot_date).date() if not hasattr(snapshot_date, "year") else snapshot_date)
        forecast_vintages = forecasts.copy()
        if not forecast_vintages.empty and snapshot_date is not None:
            vintage_snapshot_date = pd.to_datetime(snapshot_date).date()
            forecast_vintages["etl_run_id"] = run_id
            forecast_vintages["snapshot_date"] = vintage_snapshot_date
            forecast_vintages["forecast_date"] = pd.to_datetime(forecast_vintages["date"]).dt.date
            forecast_vintages["lead_days"] = (
                pd.to_datetime(forecast_vintages["forecast_date"]) - pd.Timestamp(vintage_snapshot_date)
            ).dt.days
            forecast_vintages = forecast_vintages.drop(columns=["date"])

        load_frames(engine, {
            "sales": sales,
            "products": products,
            "warehouses": warehouses,
            "inventory": inventory,
            "abc_xyz": abc_xyz,
            "replenishment": replenishment,
            "inventory_economics": inventory_economics,
            "inventory_priority": inventory_priority,
            "supplier_terms": supplier_terms_for_plan,
            "open_purchase_orders": open_orders_for_plan,
            "procurement_plan": procurement_plan,
            "demand_forecasts": forecasts,
            "forecast_evaluation": forecast_evaluation,
            "quality_rejects": rejects,
            "replenishment_history": replenishment_history,
            "procurement_plan_history": procurement_history,
            "inventory_priority_history": priority_history,
            "abc_xyz_history": abc_history,
            "forecast_evaluation_history": forecast_evaluation_history,
            "forecast_vintages": forecast_vintages,
        })
        checkpoint = None
        if normalized_watermark is not None:
            checkpoint = advance_source_checkpoint(
                engine, source_name, normalized_watermark, batch_id, run_id
            )
        metrics = {
            "source_rows": len(raw_sales),
            "accepted_rows": len(sales),
            "rejected_rows": len(rejects),
            "products": len(products),
            "replenishment_rows": len(replenishment),
            "procurement_rows": len(procurement_plan),
            "procurement_value": float(procurement_plan["order_value"].sum()) if not procurement_plan.empty else 0.0,
            "procurement_budget_blocked_rows": int(procurement_plan["budget_status"].eq("BUDGET_BLOCKED").sum()) if not procurement_plan.empty else 0,
            "supplier_terms_rows": len(raw_supplier_terms),
            "supplier_terms_accepted_rows": len(supplier_terms),
            "supplier_terms_rejected_rows": len(supplier_terms_rejects),
            "open_purchase_order_lines": len(raw_open_orders),
            "open_purchase_order_accepted_rows": len(open_purchase_orders),
            "open_purchase_order_rejected_rows": len(open_purchase_order_rejects),
            "inventory_value": float(inventory_economics["inventory_value"].sum()) if not inventory_economics.empty else 0.0,
            "excess_stock_value": float(inventory_economics["excess_stock_value"].sum()) if not inventory_economics.empty else 0.0,
            "stockout_exposure_value": float(inventory_economics["stockout_exposure_value"].sum()) if not inventory_economics.empty else 0.0,
            "forecast_rows": len(forecasts),
            "forecasted_products": int(forecasts["product_id"].nunique()) if not forecasts.empty else 0,
            "database_dialect": engine.dialect.name,
            "run_id": run_id,
            "source_batch_id": batch_id,
            "duplicate_delivery": duplicate_delivery,
            "archived_source_files": archived_files,
            "archived_source_bytes": archived_bytes,
            "source_name": source_name,
            "source_watermark": normalized_watermark,
            "checkpoint_advanced": checkpoint["advanced"] if checkpoint else False,
            "schema_drift": schema_drift,
            "reconciliation": reconciliation,
        }
        finish_etl_run(engine, run_id, "success", metrics=metrics)
        return metrics
    except Exception as exc:
        finish_etl_run(
            engine,
            run_id,
            "failed",
            metrics={"schema_drift": schema_drift, "reconciliation": reconciliation},
            error_message=f"{type(exc).__name__}: {exc}",
        )
        raise
    finally:
        engine.dispose()
