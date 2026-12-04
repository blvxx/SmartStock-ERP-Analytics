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
