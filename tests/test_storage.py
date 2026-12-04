import os

import pandas as pd
import pytest

from smartstock.storage import get_engine, load_frames, read_table


def _roundtrip(database_url: str):
    engine = get_engine(database_url)
    try:
        expected = pd.DataFrame([
            {"product_id": "TEST-1", "product_name": "Тестовый товар", "unit_cost": 125.5},
            {"product_id": "TEST-2", "product_name": "Ещё товар", "unit_cost": 80.0},
        ])
        load_frames(engine, {"products": expected})
        actual = read_table(engine, "products")
        pd.testing.assert_frame_equal(
            actual.sort_values("product_id").reset_index(drop=True),
            expected.sort_values("product_id").reset_index(drop=True),
            check_dtype=False,
        )
    finally:
        engine.dispose()


def test_sqlite_storage_roundtrip():
    _roundtrip("sqlite:///:memory:")


def test_postgresql_storage_roundtrip():
    database_url = os.getenv("SMARTSTOCK_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration URL is not configured")
    _roundtrip(database_url)


def test_source_upsert_is_idempotent_and_updates_existing_row():
    engine = get_engine("sqlite:///:memory:")
    try:
        first = pd.DataFrame([
            {"source_document_id": "DOC-1", "source_line_number": 1, "product_id": "P1", "quantity": 2},
            {"source_document_id": "DOC-1", "source_line_number": 2, "product_id": "P2", "quantity": 1},
        ])
        changed = pd.DataFrame([
            {"source_document_id": "DOC-1", "source_line_number": 1, "product_id": "P1", "quantity": 5},
        ])
        load_frames(engine, {"sales": first})
        load_frames(engine, {"sales": first})
        load_frames(engine, {"sales": changed})
        result = read_table(engine, "sales").sort_values("source_line_number")
        assert len(result) == 2
        assert result["quantity"].tolist() == [5, 1]
    finally:
        engine.dispose()


def test_inventory_upsert_uses_snapshot_business_key():
    engine = get_engine("sqlite:///:memory:")
    try:
        snapshot = pd.DataFrame([
            {"snapshot_date": "2026-01-01", "product_id": "P1", "warehouse_id": "W1", "stock_quantity": 10},
        ])
        changed = snapshot.assign(stock_quantity=7)
        load_frames(engine, {"inventory": snapshot})
        load_frames(engine, {"inventory": changed})
        result = read_table(engine, "inventory")
        assert len(result) == 1
        assert result.loc[0, "stock_quantity"] == 7
    finally:
        engine.dispose()


def test_source_upsert_is_idempotent_in_postgresql_too():
    database_url = os.getenv("SMARTSTOCK_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration URL is not configured")
    engine = get_engine(database_url)
    try:
        first = pd.DataFrame([
            {"source_document_id": "PG-DOC-1", "source_line_number": 1, "product_id": "P1", "quantity": 2},
            {"source_document_id": "PG-DOC-1", "source_line_number": 2, "product_id": "P2", "quantity": 1},
        ])
        changed = pd.DataFrame([
            {"source_document_id": "PG-DOC-1", "source_line_number": 1, "product_id": "P1", "quantity": 5},
        ])
        load_frames(engine, {"sales": first})
        load_frames(engine, {"sales": first})
        load_frames(engine, {"sales": changed})
        result = read_table(engine, "sales")
        selected = result[result["source_document_id"].eq("PG-DOC-1")]
        assert len(selected) == 2
        assert selected.loc[selected["source_line_number"].eq(1), "quantity"].iloc[0] == 5
    finally:
        engine.dispose()


def test_upsert_rejects_missing_business_key():
    engine = get_engine("sqlite:///:memory:")
    try:
        with pytest.raises(ValueError, match="missing upsert key"):
            load_frames(engine, {"sales": pd.DataFrame({"product_id": ["P1"]})})
    finally:
        engine.dispose()
