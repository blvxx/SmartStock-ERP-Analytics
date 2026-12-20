from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from smartstock.data_quality import validate_inventory, validate_products, validate_sales, validate_warehouses
from smartstock.demo_data import generate_demo_data
from smartstock.etl import run_etl
from smartstock.operations import list_etl_run_summaries
from smartstock.storage import get_engine, get_source_checkpoint, read_source_file, read_table


def test_generator_creates_expected_files(tmp_path: Path):
    frames = generate_demo_data(tmp_path, seed=7, months=3)
    assert set(frames) == {"sales", "products", "warehouses", "inventory", "supplier_terms", "open_purchase_orders"}
    assert (tmp_path / "sales.csv").exists()
    assert (tmp_path / "supplier_terms.csv").exists()
    assert (tmp_path / "open_purchase_orders.csv").exists()


def test_duplicate_and_return_sign_validation():
    df = pd.DataFrame([
        {"source_document_id": "D1", "source_line_number": 1, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 2, "revenue": 20, "cost": 10, "operation_type": "SALE"},
        {"source_document_id": "D1", "source_line_number": 1, "date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "quantity": 2, "revenue": 20, "cost": 10, "operation_type": "SALE"},
        {"source_document_id": "R1", "source_line_number": 1, "date": "2026-01-02", "product_id": "P1", "warehouse_id": "W1", "quantity": -1, "revenue": -10, "cost": -5, "operation_type": "RETURN"},
    ])
    accepted, rejected = validate_sales(df)
    assert len(accepted) == 2 and len(rejected) == 1
    assert set(accepted.operation_type) == {"SALE", "RETURN"}
    assert str(accepted["source_line_number"].dtype) == "int64"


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


def test_repeated_etl_run_updates_source_rows_without_duplicating(tmp_path: Path):
    data_dir = tmp_path / "raw"
    database_url = f"sqlite:///{tmp_path / 'smartstock-test.db'}"
    frames = generate_demo_data(data_dir, seed=11, months=3)
    first = run_etl(data_dir, database_url)
    engine = get_engine(database_url)
    try:
        initial_sales = read_table(engine, "sales")
        assert len(initial_sales) == first["accepted_rows"]

        source_key = frames["sales"].iloc[0]
        changed_sales = pd.read_csv(data_dir / "sales.csv")
        match = (
            changed_sales["source_document_id"].eq(source_key["source_document_id"])
            & changed_sales["source_line_number"].eq(source_key["source_line_number"])
        )
        changed_sales.loc[match, "revenue"] = changed_sales.loc[match, "revenue"] + 1
        changed_sales.to_csv(data_dir / "sales.csv", index=False)

        second = run_etl(data_dir, database_url)
        refreshed_sales = read_table(engine, "sales")
        assert len(refreshed_sales) == len(initial_sales)
        assert second["accepted_rows"] == first["accepted_rows"]
        runs = read_table(engine, "etl_runs").sort_values("started_at")
        assert len(runs) == 2
        assert set(runs["status"]) == {"success"}
        assert "sha256" in str(runs.iloc[-1]["source_manifest"])
        updated = refreshed_sales[
            refreshed_sales["source_document_id"].eq(source_key["source_document_id"])
            & refreshed_sales["source_line_number"].eq(source_key["source_line_number"])
        ]
        assert len(updated) == 1
        assert updated.iloc[0]["revenue"] == source_key["revenue"] + 1
    finally:
        engine.dispose()


def test_etl_transforms_archived_bytes_not_mutated_source_paths(tmp_path, monkeypatch):
    import smartstock.etl as etl_module

    data_dir = tmp_path / "mutable-source"
    database_url = f"sqlite:///{tmp_path / 'archived-source.db'}"
    generate_demo_data(data_dir, seed=29, months=3)
    original_sales = pd.read_csv(data_dir / "sales.csv")
    source_row = original_sales.iloc[0]
    original_revenue = float(source_row["revenue"])
    original_archive = etl_module.archive_source_files

    def archive_then_mutate(engine, batch_id, source_dir, manifest):
        result = original_archive(engine, batch_id, source_dir, manifest)
        mutated = pd.read_csv(source_dir / "sales.csv")
        mutated.loc[0, "revenue"] = original_revenue + 999999
        mutated.to_csv(source_dir / "sales.csv", index=False)
        return result

    monkeypatch.setattr(etl_module, "archive_source_files", archive_then_mutate)
    etl_module.run_etl(data_dir, database_url)

    engine = get_engine(database_url)
    try:
        stored = read_table(engine, "sales")
        selected = stored[
            stored["source_document_id"].eq(source_row["source_document_id"])
            & stored["source_line_number"].eq(source_row["source_line_number"])
        ]
        assert len(selected) == 1
        assert float(selected.iloc[0]["revenue"]) == original_revenue
    finally:
        engine.dispose()


def test_failed_etl_run_is_audited(tmp_path: Path):
    database_url = f"sqlite:///{tmp_path / 'failed-etl.db'}"
    with pytest.raises(FileNotFoundError):
        run_etl(tmp_path / "missing", database_url)
    engine = get_engine(database_url)
    try:
        runs = read_table(engine, "etl_runs")
        assert len(runs) == 1
        assert runs.iloc[0]["status"] == "failed"
        assert "Missing input files" in runs.iloc[0]["error_message"]
        assert runs.iloc[0]["finished_at"] is not None
    finally:
        engine.dispose()


def test_dimension_and_inventory_validators_reject_bad_source_rows():
    products = pd.DataFrame([
        {"product_id": "P1", "product_name": "Товар", "category": "Категория", "unit": "шт", "unit_cost": 10, "lead_time_days": 5},
        {"product_id": "P1", "product_name": "Дубликат", "category": "Категория", "unit": "шт", "unit_cost": 10, "lead_time_days": 5},
        {"product_id": "P2", "product_name": "Ошибка", "category": "Категория", "unit": "шт", "unit_cost": -1, "lead_time_days": 5},
        {"product_id": "P3", "product_name": "Без категории", "category": "   ", "unit": "шт", "unit_cost": 10, "lead_time_days": 5},
        {"product_id": "P4", "product_name": "Без единицы", "category": "Категория", "unit": "", "unit_cost": 10, "lead_time_days": 5},
    ])
    accepted_products, rejected_products = validate_products(products)
    assert accepted_products["product_id"].tolist() == ["P1"]
    assert set(rejected_products["reject_reason"]) == {
        "duplicate_product_id",
        "negative_unit_cost",
        "missing_product_category",
        "missing_product_unit",
    }

    warehouses = pd.DataFrame([
        {"warehouse_id": "W1", "warehouse_name": "Склад"},
        {"warehouse_id": "W1", "warehouse_name": "Дубликат"},
    ])
    accepted_warehouses, rejected_warehouses = validate_warehouses(warehouses)
    assert len(accepted_warehouses) == 1
    assert rejected_warehouses.iloc[0]["reject_reason"] == "duplicate_warehouse_id"

    inventory = pd.DataFrame([
        {"snapshot_date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "stock_quantity": 5, "unit_cost": 10},
        {"snapshot_date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "stock_quantity": 7, "unit_cost": 10},
        {"snapshot_date": "2026-01-01", "product_id": "P2", "warehouse_id": "W1", "stock_quantity": -2, "unit_cost": 10},
    ])
    accepted_inventory, rejected_inventory = validate_inventory(inventory)
    assert len(accepted_inventory) == 1
    assert set(rejected_inventory["reject_reason"]) == {"duplicate_inventory_key", "negative_stock"}


def test_etl_audit_flags_exact_source_replay(tmp_path: Path):
    data_dir = tmp_path / "raw-replay"
    database_url = f"sqlite:///{tmp_path / 'replay.db'}"
    generate_demo_data(data_dir, seed=19, months=3)

    first = run_etl(data_dir, database_url)
    second = run_etl(data_dir, database_url)
    assert first["duplicate_delivery"] is False
    assert second["duplicate_delivery"] is True
    assert first["source_batch_id"] == second["source_batch_id"]
    assert first["archived_source_files"] == 6
    assert second["archived_source_files"] == 0

    engine = get_engine(database_url)
    try:
        runs = read_table(engine, "etl_runs").sort_values("started_at")
        assert runs["duplicate_delivery"].tolist() == [0, 1]
        assert runs["source_batch_id"].nunique() == 1
        batches = read_table(engine, "source_batches")
        archived_sales = read_source_file(engine, first["source_batch_id"], "sales.csv")
        assert archived_sales.startswith(b"source_document_id")
        assert len(batches) == 1
        assert batches.iloc[0]["delivery_count"] == 2
    finally:
        engine.dispose()



def test_etl_persists_supplier_inputs_and_procurement_proposal(tmp_path: Path):
    data_dir = tmp_path / "procurement-inputs"
    database_url = f"sqlite:///{tmp_path / 'procurement.db'}"
    generate_demo_data(data_dir, seed=31, months=3)
    metrics = run_etl(data_dir, database_url)
    engine = get_engine(database_url)
    try:
        terms = read_table(engine, "supplier_terms")
        orders = read_table(engine, "open_purchase_orders")
        plan = read_table(engine, "procurement_plan")
        assert len(terms) == 30
        assert len(orders) > 0
        assert len(plan) == metrics["procurement_rows"]
        assert set(plan["budget_status"]).issubset({
            "PROPOSED", "COVERED_BY_STOCK_OR_INBOUND", "MISSING_TERMS"
        })
        assert metrics["supplier_terms_rows"] == len(terms)
        assert metrics["open_purchase_order_lines"] == len(orders)
    finally:
        engine.dispose()


def test_etl_supports_legacy_sources_without_optional_procurement_files(tmp_path: Path):
    data_dir = tmp_path / "legacy-inputs"
    database_url = f"sqlite:///{tmp_path / 'legacy-procurement.db'}"
    generate_demo_data(data_dir, seed=32, months=3)
    (data_dir / "supplier_terms.csv").unlink()
    (data_dir / "open_purchase_orders.csv").unlink()
    metrics = run_etl(data_dir, database_url)
    engine = get_engine(database_url)
    try:
        assert read_table(engine, "supplier_terms").empty
        assert read_table(engine, "open_purchase_orders").empty
        plan = read_table(engine, "procurement_plan")
        assert not plan.empty
        assert set(plan["budget_status"]) == {"MISSING_TERMS"}
        assert metrics["archived_source_files"] == 4
    finally:
        engine.dispose()

def test_failed_etl_rolls_back_accepted_marts_and_does_not_advance_checkpoint(
    tmp_path: Path,
):
    data_dir = tmp_path / "checkpoint-input"
    database_url = f"sqlite:///{tmp_path / 'checkpoint-rollback.db'}"
    frames = generate_demo_data(data_dir, seed=41, months=3)
    source_name = "1c_ut"
    first = run_etl(
        data_dir,
        database_url,
        source_name=source_name,
        watermark="2026-12-05T00:00:00Z",
    )

    engine = get_engine(database_url)
    try:
        checkpoint_before = get_source_checkpoint(engine, source_name)
        assert checkpoint_before is not None
        sales_before = read_table(engine, "sales").sort_values(
            ["source_document_id", "source_line_number"]
        ).reset_index(drop=True)
        replenishment_before = read_table(engine, "replenishment")
        assert not replenishment_before.empty

        source_key = frames["sales"].iloc[0]
        changed_sales = pd.read_csv(data_dir / "sales.csv")
        match = (
            changed_sales["source_document_id"].eq(source_key["source_document_id"])
            & changed_sales["source_line_number"].eq(source_key["source_line_number"])
        )
        changed_sales.loc[match, "revenue"] = changed_sales.loc[match, "revenue"] + 123.45
        changed_sales.to_csv(data_dir / "sales.csv", index=False)

        # Fail after source upserts and an earlier derived-table refresh have begun.
        # load_frames owns the transaction, so the entire write batch must roll back.
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE TRIGGER fail_replenishment_insert "
                "BEFORE INSERT ON replenishment "
                "BEGIN SELECT RAISE(ABORT, 'simulated replenishment write failure'); END"
            ))
    finally:
        engine.dispose()

    with pytest.raises(IntegrityError, match="simulated replenishment write failure"):
        run_etl(
            data_dir,
            database_url,
            source_name=source_name,
            watermark="2026-12-06T00:00:00Z",
        )

    engine = get_engine(database_url)
    try:
        checkpoint_after = get_source_checkpoint(engine, source_name)
        assert checkpoint_after is not None
        for field in ("watermark_value", "batch_id", "etl_run_id"):
            assert checkpoint_after[field] == checkpoint_before[field]

        sales_after = read_table(engine, "sales").sort_values(
            ["source_document_id", "source_line_number"]
        ).reset_index(drop=True)
        pd.testing.assert_frame_equal(sales_after, sales_before, check_dtype=False)

        replenishment_after = read_table(engine, "replenishment")
        sort_columns = [
            column for column in ("snapshot_date", "product_id", "warehouse_id")
            if column in replenishment_before.columns
        ]
        pd.testing.assert_frame_equal(
            replenishment_after.sort_values(sort_columns).reset_index(drop=True),
            replenishment_before.sort_values(sort_columns).reset_index(drop=True),
            check_dtype=False,
        )

        runs = read_table(engine, "etl_runs").sort_values("started_at")
        assert runs["status"].tolist() == ["success", "failed"]
        assert "simulated replenishment write failure" in runs.iloc[-1]["error_message"]
        assert first["checkpoint_advanced"] is True
    finally:
        engine.dispose()


def test_etl_archives_additive_columns_reports_them_and_exposes_history_summary(
    tmp_path: Path,
):
    data_dir = tmp_path / "schema-addition"
    database_url = f"sqlite:///{tmp_path / 'schema-addition.db'}"
    generate_demo_data(data_dir, seed=73, months=3)

    products = pd.read_csv(data_dir / "products.csv")
    products["new_source_note"] = "PRIVATE-ADDITIVE-CELL"
    products.to_csv(data_dir / "products.csv", index=False)

    metrics = run_etl(data_dir, database_url)
    drift = metrics["schema_drift"]
    product_drift = drift["files"]["products.csv"]

    assert product_drift["status"] == "additive"
    assert product_drift["optional_additions"] == ["new_source_note"]
    assert drift["summary"]["optional_additions"] == 1

    engine = get_engine(database_url)
    try:
        # The complete CSV remains recoverable from the immutable source archive.
        archived = read_source_file(
            engine, metrics["source_batch_id"], "products.csv"
        ).decode("utf-8")
        assert "new_source_note" in archived
        assert "PRIVATE-ADDITIVE-CELL" in archived

        # The unreviewed addition is not inserted into the versioned analytics table.
        products_table = read_table(engine, "products")
        assert "new_source_note" not in products_table.columns

        history = list_etl_run_summaries(engine, run_id=metrics["run_id"])
        history_drift = history["runs"][0]["schema_drift"]
        assert history_drift["files"]["products.csv"]["optional_additions"] == [
            "new_source_note"
        ]
        assert "PRIVATE-ADDITIVE-CELL" not in str(history_drift)
    finally:
        engine.dispose()


def test_failed_etl_persists_missing_required_schema_drift(tmp_path: Path):
    data_dir = tmp_path / "schema-missing"
    database_url = f"sqlite:///{tmp_path / 'schema-missing.db'}"
    generate_demo_data(data_dir, seed=74, months=3)

    products = pd.read_csv(data_dir / "products.csv").drop(columns=["category"])
    products.to_csv(data_dir / "products.csv", index=False)

    with pytest.raises(ValueError, match="Missing products columns"):
        run_etl(data_dir, database_url)

    engine = get_engine(database_url)
    try:
        failed = read_table(engine, "etl_runs").iloc[0]
        assert failed["status"] == "failed"
        drift = failed["schema_drift"]
        if isinstance(drift, str):
            import json

            drift = json.loads(drift)
        assert drift["files"]["products.csv"]["status"] == "drift"
        assert drift["files"]["products.csv"]["missing_required_columns"] == [
            "category"
        ]
        assert drift["summary"]["missing_required_columns"] == 1
    finally:
        engine.dispose()



def test_etl_quarantines_invalid_optional_procurement_rows_and_records_reason_counts(tmp_path: Path):
    data_dir = tmp_path / "optional-procurement-quality"
    database_url = f"sqlite:///{tmp_path / 'optional-procurement-quality.db'}"
    generate_demo_data(data_dir, seed=121, months=3)

    terms = pd.read_csv(data_dir / "supplier_terms.csv")
    terms.loc[terms.index[0], "unit_cost"] = -1
    terms = pd.concat([terms, terms.iloc[[1]]], ignore_index=True)
    terms.to_csv(data_dir / "supplier_terms.csv", index=False)

    orders = pd.read_csv(data_dir / "open_purchase_orders.csv")
    assert len(orders) > 1
    orders.loc[orders.index[0], "expected_receipt_date"] = "not-a-date"
    orders = pd.concat([orders, orders.iloc[[1]]], ignore_index=True)
    orders.to_csv(data_dir / "open_purchase_orders.csv", index=False)

    metrics = run_etl(data_dir, database_url)
    reconciliation = metrics["reconciliation"]
    supplier_summary = reconciliation["optional_inputs"]["supplier_terms.csv"]
    order_summary = reconciliation["optional_inputs"]["open_purchase_orders.csv"]

    assert reconciliation["summary"]["balanced"] is True
    assert supplier_summary["source_rows"] == len(terms)
    assert supplier_summary["validation_rejected_rows"] == 3
    assert supplier_summary["rejected_by_reason"]["negative_unit_cost"] == 1
    assert supplier_summary["rejected_by_reason"]["duplicate_supplier_product_key"] == 2
    assert supplier_summary["accepted_rows"] + supplier_summary["validation_rejected_rows"] == len(terms)
    assert order_summary["source_rows"] == len(orders)
    assert order_summary["validation_rejected_rows"] == 3
    assert order_summary["rejected_by_reason"]["invalid_expected_receipt_date"] == 1
    assert order_summary["rejected_by_reason"]["duplicate_purchase_order_line"] == 2
    assert order_summary["accepted_rows"] + order_summary["validation_rejected_rows"] == len(orders)
    assert order_summary["included_in_core_totals"] is False

    engine = get_engine(database_url)
    try:
        assert len(read_table(engine, "supplier_terms")) == supplier_summary["accepted_rows"]
        assert len(read_table(engine, "open_purchase_orders")) == order_summary["accepted_rows"]
        history = list_etl_run_summaries(engine, run_id=metrics["run_id"])
        stored_optional = history["runs"][0]["reconciliation"]["optional_inputs"]
        assert stored_optional["supplier_terms.csv"]["rejected_by_reason"] == supplier_summary["rejected_by_reason"]
        assert history["runs"][0]["status"] == "success"
    finally:
        engine.dispose()
