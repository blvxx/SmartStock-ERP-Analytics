import json

import pandas as pd
import pytest

from smartstock.demo_data import generate_demo_data
from smartstock.etl import run_etl
from smartstock.operations import list_etl_run_summaries
from smartstock.reconciliation import build_row_reconciliation
from smartstock.storage import get_engine, read_table


def test_row_reconciliation_balances_validation_and_reference_rejections():
    result = build_row_reconciliation(
        source_rows={"sales": 10, "products": 4, "warehouses": 2, "inventory": 8},
        accepted_rows={"sales": 8, "products": 3, "warehouses": 2, "inventory": 7},
        validation_rejected_rows={"sales": 1, "products": 1, "warehouses": 0, "inventory": 0},
        reference_rejected_rows={"sales": 1, "inventory": 1},
        optional_inputs={"supplier_terms.csv": 5, "open_purchase_orders.csv": 3},
    )

    assert result["summary"] == {
        "source_rows": 24,
        "accepted_rows": 20,
        "validation_rejected_rows": 2,
        "reference_rejected_rows": 2,
        "rejected_rows": 4,
        "unaccounted_rows": 0,
        "balanced": True,
    }
    assert result["entities"]["sales"]["balanced"] is True
    assert result["entities"]["inventory"]["reference_rejected_rows"] == 1
    assert result["optional_inputs"]["supplier_terms.csv"]["rows_read"] == 5
    assert result["optional_inputs"]["supplier_terms.csv"]["included_in_core_totals"] is False
    assert result["optional_inputs"]["supplier_terms.csv"]["row_level_reject_counts_available"] is False


def test_row_reconciliation_flags_unaccounted_rows():
    result = build_row_reconciliation(
        source_rows={"sales": 10, "products": 0, "warehouses": 0, "inventory": 0},
        accepted_rows={"sales": 8, "products": 0, "warehouses": 0, "inventory": 0},
        validation_rejected_rows={"sales": 1, "products": 0, "warehouses": 0, "inventory": 0},
    )

    assert result["summary"]["unaccounted_rows"] == 1
    assert result["summary"]["balanced"] is False
    assert result["entities"]["sales"]["balanced"] is False


@pytest.mark.parametrize(
    "counts",
    [
        {"sales": -1, "products": 0, "warehouses": 0, "inventory": 0},
        {"sales": 1.5, "products": 0, "warehouses": 0, "inventory": 0},
    ],
)
def test_row_reconciliation_rejects_invalid_counts(counts):
    with pytest.raises(ValueError, match="non-negative integer"):
        build_row_reconciliation(
            source_rows=counts,
            accepted_rows={"sales": 0, "products": 0, "warehouses": 0, "inventory": 0},
            validation_rejected_rows={"sales": 0, "products": 0, "warehouses": 0, "inventory": 0},
        )


def test_etl_persists_balanced_per_entity_reconciliation(tmp_path):
    data_dir = tmp_path / "source"
    database_url = f"sqlite:///{tmp_path / 'reconciliation.db'}"
    generate_demo_data(data_dir, seed=91, months=3)

    sales = pd.read_csv(data_dir / "sales.csv")
    sales.loc[sales.index[0], "product_id"] = "UNKNOWN-PRODUCT"
    sales.to_csv(data_dir / "sales.csv", index=False)

    products = pd.read_csv(data_dir / "products.csv")
    invalid_product = products.iloc[0].copy()
    invalid_product["product_id"] = "BROKEN-PRODUCT"
    invalid_product["category"] = "   "
    products = pd.concat(
        [products, pd.DataFrame([invalid_product])],
        ignore_index=True,
    )
    products.to_csv(data_dir / "products.csv", index=False)

    inventory = pd.read_csv(data_dir / "inventory.csv")
    inventory.loc[inventory.index[0], "warehouse_id"] = "UNKNOWN-WAREHOUSE"
    inventory.to_csv(data_dir / "inventory.csv", index=False)

    metrics = run_etl(data_dir, database_url)
    reconciliation = metrics["reconciliation"]

    assert reconciliation["summary"]["balanced"] is True
    assert reconciliation["entities"]["sales"]["reference_rejected_rows"] == 1
    assert reconciliation["entities"]["products"]["validation_rejected_rows"] == 1
    assert reconciliation["entities"]["inventory"]["reference_rejected_rows"] == 1
    assert reconciliation["summary"]["rejected_rows"] == metrics["rejected_rows"]

    expected_core_rows = sum(
        len(pd.read_csv(data_dir / filename))
        for filename in ("sales.csv", "products.csv", "warehouses.csv", "inventory.csv")
    )
    assert reconciliation["summary"]["source_rows"] == expected_core_rows

    engine = get_engine(database_url)
    try:
        stored = read_table(engine, "etl_runs").iloc[0]["reconciliation"]
        if isinstance(stored, str):
            stored = json.loads(stored)
        assert stored["summary"]["balanced"] is True

        history = list_etl_run_summaries(engine, run_id=metrics["run_id"])
        history_reconciliation = history["runs"][0]["reconciliation"]
        assert history_reconciliation["summary"]["accepted_rows"] == (
            reconciliation["summary"]["accepted_rows"]
        )
        assert history_reconciliation["optional_inputs"]["supplier_terms.csv"]["included_in_core_totals"] is False
    finally:
        engine.dispose()



def test_optional_procurement_reconciliation_balances_rows_and_counts_reasons():
    result = build_row_reconciliation(
        source_rows={"sales": 0, "products": 0, "warehouses": 0, "inventory": 0},
        accepted_rows={"sales": 0, "products": 0, "warehouses": 0, "inventory": 0},
        validation_rejected_rows={"sales": 0, "products": 0, "warehouses": 0, "inventory": 0},
        optional_inputs={
            "supplier_terms.csv": {
                "source_rows": 5,
                "accepted_rows": 2,
                "validation_rejected_rows": 3,
                "rejected_by_reason": {
                    "negative_unit_cost": 1,
                    "duplicate_supplier_product_key": 2,
                },
            },
        },
    )

    optional = result["optional_inputs"]["supplier_terms.csv"]
    assert result["version"] == 2
    assert result["summary"]["balanced"] is True
    assert optional["rows_read"] == 5
    assert optional["accepted_rows"] == 2
    assert optional["validation_rejected_rows"] == 3
    assert optional["rejected_by_reason"] == {
        "duplicate_supplier_product_key": 2,
        "negative_unit_cost": 1,
    }
    assert optional["unaccounted_rows"] == 0
    assert optional["balanced"] is True
    assert optional["included_in_core_totals"] is False
    assert optional["row_level_reject_counts_available"] is True
    assert "cell values" in optional["validation_note"]
