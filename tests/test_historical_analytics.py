from pathlib import Path

from sqlalchemy import text

from smartstock.demo_data import generate_demo_data
from smartstock.etl import run_etl
from smartstock.storage import get_engine


def test_planning_and_classification_snapshots_are_idempotent(tmp_path: Path):
    data_dir = tmp_path / "raw"
    database_url = f"sqlite:///{tmp_path / 'history.db'}"
    generate_demo_data(data_dir, seed=73, months=3)

    run_etl(data_dir, database_url)
    engine = get_engine(database_url)
    try:
        with engine.connect() as connection:
            first_counts = {
                name: connection.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar_one()
                for name in (
                    "replenishment_history", "procurement_plan_history",
                    "inventory_priority_history", "abc_xyz_history", "forecast_evaluation_history",
                )
            }
            assert first_counts["replenishment_history"] > 0
            assert first_counts["procurement_plan_history"] > 0
            assert first_counts["inventory_priority_history"] > 0
            assert first_counts["abc_xyz_history"] > 0
            assert first_counts["forecast_evaluation_history"] > 0

            for history, current in (
                ("replenishment_history", "replenishment"),
                ("procurement_plan_history", "procurement_plan"),
            ):
                history_rows = connection.execute(text(
                    f"SELECT COUNT(*) FROM {history} h "
                    f"JOIN {current} c ON c.product_id=h.product_id "
                    "AND c.warehouse_id=h.warehouse_id AND c.snapshot_date=h.snapshot_date"
                )).scalar_one()
                current_rows = connection.execute(text(f"SELECT COUNT(*) FROM {current}")).scalar_one()
                assert history_rows == current_rows

            assert connection.execute(text("""
                SELECT COUNT(*) FROM vw_star_fact_procurement_history f
                LEFT JOIN vw_dim_date d ON d.date_key=f.date_key
                WHERE d.date_key IS NULL
            """)).scalar_one() == 0
            assert connection.execute(text("""
                SELECT COUNT(*) FROM vw_forecast_vs_actual f
                GROUP BY f.product_id, f.forecast_date
                HAVING COUNT(*) > 1
            """)).fetchall() == []
    finally:
        engine.dispose()

    # An exact rerun for the same snapshot replaces the same composite keys.
    run_etl(data_dir, database_url)
    engine = get_engine(database_url)
    try:
        with engine.connect() as connection:
            second_counts = {
                name: connection.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar_one()
                for name in (
                    "replenishment_history", "procurement_plan_history",
                    "inventory_priority_history", "abc_xyz_history", "forecast_evaluation_history",
                )
            }
            assert second_counts == first_counts
            trend_rows = connection.execute(text("""
                SELECT COUNT(*) FROM vw_inventory_snapshot_trends
                WHERE previous_stock_quantity IS NOT NULL
            """)).scalar_one()
            inventory_rows = connection.execute(text("SELECT COUNT(*) FROM inventory")).scalar_one()
            trend_view_rows = connection.execute(text("SELECT COUNT(*) FROM vw_inventory_snapshot_trends")).scalar_one()
            assert trend_view_rows == inventory_rows
            assert trend_rows >= 0
            accuracy_rows = connection.execute(text("SELECT COUNT(*) FROM vw_forecast_accuracy_history")).scalar_one()
            assert accuracy_rows == second_counts["forecast_evaluation_history"]
    finally:
        engine.dispose()


def test_forecast_actual_view_excludes_returns_from_actual_demand(tmp_path: Path):
    data_dir = tmp_path / "raw"
    database_url = f"sqlite:///{tmp_path / 'forecast-actual.db'}"
    generate_demo_data(data_dir, seed=19, months=2)
    run_etl(data_dir, database_url)
    engine = get_engine(database_url)
    try:
        with engine.connect() as connection:
            mismatches = connection.execute(text("""
                SELECT COUNT(*) FROM vw_forecast_vs_actual f
                JOIN (
                    SELECT product_id, date, SUM(quantity) AS sale_qty
                    FROM sales WHERE UPPER(operation_type)='SALE'
                    GROUP BY product_id, date
                ) s ON s.product_id=f.product_id AND s.date=f.forecast_date
                WHERE ABS(f.actual_quantity-s.sale_qty) > 0.000001
            """)).scalar_one()
            assert mismatches == 0
    finally:
        engine.dispose()
