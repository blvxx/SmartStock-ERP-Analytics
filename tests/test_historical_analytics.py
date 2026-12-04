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
            future_rows = connection.execute(text("""
                SELECT COUNT(*) FROM vw_forecast_vs_actual
                WHERE forecast_date > (SELECT MAX(date) FROM sales)
                  AND actual_quantity IS NOT NULL
            """)).scalar_one()
            assert future_rows == 0
    finally:
        engine.dispose()


def test_forecast_vintages_are_immutable_and_gain_actuals_later(tmp_path: Path):
    data_dir = tmp_path / "raw"
    database_url = f"sqlite:///{tmp_path / 'forecast-vintages.db'}"
    generate_demo_data(data_dir, seed=29, months=3)

    first_metrics = run_etl(data_dir, database_url)
    engine = get_engine(database_url)
    try:
        with engine.begin() as connection:
            vintage = connection.execute(text("""
                SELECT etl_run_id, product_id, forecast_date, forecast_quantity
                FROM forecast_vintages
                ORDER BY product_id, forecast_date
                LIMIT 1
            """)).mappings().one()
            assert vintage["etl_run_id"] == first_metrics["run_id"]
            future_row = connection.execute(text("""
                SELECT actual_quantity, absolute_error
                FROM vw_forecast_vintage_vs_actual
                WHERE etl_run_id=:run_id AND product_id=:product_id
                  AND forecast_date=:forecast_date
            """), {
                "run_id": vintage["etl_run_id"],
                "product_id": vintage["product_id"],
                "forecast_date": vintage["forecast_date"],
            }).mappings().one()
            assert future_row["actual_quantity"] is None
            assert future_row["absolute_error"] is None

            warehouse_id = connection.execute(text("""
                SELECT warehouse_id FROM sales WHERE product_id=:product_id LIMIT 1
            """), {"product_id": vintage["product_id"]}).scalar_one()
            connection.execute(text("""
                INSERT INTO sales (
                    source_document_id, source_line_number, date, product_id,
                    warehouse_id, quantity, revenue, cost, operation_type,
                    gross_profit, gross_margin, month
                ) VALUES (
                    'vintage-actual-test', 1, :date, :product_id,
                    :warehouse_id, 10, 100, 60, 'SALE', 40, 0.4,
                    substr(CAST(:date AS VARCHAR), 1, 7)
                )
            """), {
                "date": vintage["forecast_date"],
                "product_id": vintage["product_id"],
                "warehouse_id": warehouse_id,
            })
            matured = connection.execute(text("""
                SELECT actual_quantity, absolute_error
                FROM vw_forecast_vintage_vs_actual
                WHERE etl_run_id=:run_id AND product_id=:product_id
                  AND forecast_date=:forecast_date
            """), {
                "run_id": vintage["etl_run_id"],
                "product_id": vintage["product_id"],
                "forecast_date": vintage["forecast_date"],
            }).mappings().one()
            assert matured["actual_quantity"] == 10
            assert abs(matured["absolute_error"] - abs(vintage["forecast_quantity"] - 10)) < 1e-8
            accuracy_rows = connection.execute(text("""
                SELECT COUNT(*) FROM vw_forecast_vintage_accuracy
                WHERE etl_run_id=:run_id
            """), {"run_id": first_metrics["run_id"]}).scalar_one()
            assert accuracy_rows > 0
    finally:
        engine.dispose()

    # Even when the next run uses the same snapshot date, it receives a
    # distinct run ID and does not overwrite the original forecast vintage.
    second_metrics = run_etl(data_dir, database_url)
    assert second_metrics["run_id"] != first_metrics["run_id"]
    engine = get_engine(database_url)
    try:
        with engine.connect() as connection:
            run_count = connection.execute(text("""
                SELECT COUNT(DISTINCT etl_run_id) FROM forecast_vintages
            """)).scalar_one()
            assert run_count == 2
            original_count = connection.execute(text("""
                SELECT COUNT(*) FROM forecast_vintages WHERE etl_run_id=:run_id
            """), {"run_id": first_metrics["run_id"]}).scalar_one()
            latest_count = connection.execute(text("""
                SELECT COUNT(*) FROM forecast_vintages WHERE etl_run_id=:run_id
            """), {"run_id": second_metrics["run_id"]}).scalar_one()
            assert original_count > 0
            assert latest_count == original_count
    finally:
        engine.dispose()
