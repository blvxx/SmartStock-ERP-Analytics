from pathlib import Path

import pandas as pd
from sqlalchemy import text

from smartstock.demo_data import generate_demo_data
from smartstock.etl import run_etl
from smartstock.storage import get_engine


def test_power_bi_star_schema_views_preserve_fact_grains(tmp_path: Path):
    data_dir = tmp_path / "raw"
    database_url = f"sqlite:///{tmp_path / 'star-schema.db'}"
    generate_demo_data(data_dir, seed=41, months=3)
    run_etl(data_dir, database_url)

    engine = get_engine(database_url)
    try:
        with engine.connect() as connection:
            expected = {
                "vw_star_fact_sales": "sales",
                "vw_star_fact_inventory": "inventory",
                "vw_star_fact_replenishment": "replenishment",
                "vw_star_fact_forecast": "demand_forecasts",
                "vw_star_fact_procurement": "procurement_plan",
            }
            for view_name, table_name in expected.items():
                view_count = connection.execute(text(f"SELECT COUNT(*) FROM {view_name}")).scalar_one()
                table_count = connection.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar_one()
                assert view_count == table_count, (view_name, table_name)

            # Every emitted fact date must resolve to the shared date dimension.
            for view_name in expected:
                orphan_count = connection.execute(text(
                    f"SELECT COUNT(*) FROM {view_name} f "
                    "LEFT JOIN vw_dim_date d ON d.date_key = f.date_key "
                    "WHERE f.date_key IS NOT NULL AND d.date_key IS NULL"
                )).scalar_one()
                assert orphan_count == 0, view_name

            product_orphans = connection.execute(text("""
                SELECT COUNT(*) FROM vw_star_fact_sales f
                LEFT JOIN vw_dim_product d ON d.product_id = f.product_id
                WHERE d.product_id IS NULL
            """)).scalar_one()
            assert product_orphans == 0

            warehouse_orphans = connection.execute(text("""
                SELECT COUNT(*) FROM vw_star_fact_inventory f
                LEFT JOIN vw_dim_warehouse d ON d.warehouse_id = f.warehouse_id
                WHERE d.warehouse_id IS NULL
            """)).scalar_one()
            assert warehouse_orphans == 0

            supplier_orphans = connection.execute(text("""
                SELECT COUNT(*) FROM vw_star_fact_procurement f
                LEFT JOIN vw_dim_supplier d ON d.supplier_id = f.supplier_id
                WHERE f.supplier_id IS NOT NULL AND d.supplier_id IS NULL
            """)).scalar_one()
            assert supplier_orphans == 0

            duplicate_suppliers = connection.execute(text("""
                SELECT supplier_id, COUNT(*) AS n FROM vw_dim_supplier
                GROUP BY supplier_id HAVING COUNT(*) > 1
            """)).all()
            assert duplicate_suppliers == []

            date_rows = connection.execute(text("""
                SELECT date_key, calendar_year, calendar_quarter, month_number
                FROM vw_dim_date ORDER BY date_key
            """)).all()
            assert date_rows
            for date_key, year, quarter, month in date_rows:
                assert date_key[:4] == str(year)
                assert quarter == (month - 1) // 3 + 1

            duplicate_dates = connection.execute(text("""
                SELECT date_key, COUNT(*) AS n FROM vw_dim_date
                GROUP BY date_key HAVING COUNT(*) > 1
            """)).all()
            assert duplicate_dates == []
    finally:
        engine.dispose()
