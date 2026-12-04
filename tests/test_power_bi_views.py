from pathlib import Path

from sqlalchemy import text

from smartstock.storage import get_engine, upgrade_schema


def test_power_bi_views_expose_facts_and_dimensions(tmp_path: Path):
    database_url = f"sqlite:///{tmp_path / 'semantic-views.db'}"
    upgrade_schema(database_url)
    engine = get_engine(database_url)
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO products (product_id, product_name, category, unit, unit_cost, lead_time_days)
                VALUES ('P1', 'Widget', 'A', 'pcs', 10, 5)
            """))
            conn.execute(text("""
                INSERT INTO warehouses (warehouse_id, warehouse_name)
                VALUES ('W1', 'Main warehouse')
            """))
            conn.execute(text("""
                INSERT INTO sales (
                    source_document_id, source_line_number, date, product_id, warehouse_id,
                    quantity, revenue, cost, operation_type, gross_profit, gross_margin, month
                ) VALUES ('D1', 1, '2026-12-01', 'P1', 'W1', 2, 40, 20, 'SALE', 20, 0.5, '2026-12')
            """))
            conn.execute(text("""
                INSERT INTO inventory (snapshot_date, product_id, warehouse_id, stock_quantity, unit_cost)
                VALUES ('2026-12-01', 'P1', 'W1', 5, 10)
            """))
            conn.execute(text("""
                INSERT INTO inventory_economics (
                    product_id, warehouse_id, snapshot_date, product_name, category, current_stock,
                    unit_cost, inventory_value, avg_daily_demand, days_of_cover, target_stock_units,
                    excess_stock_units, excess_stock_value, shortage_units, shortage_value,
                    annual_holding_cost_estimate, stockout_exposure_value
                ) VALUES ('P1', 'W1', '2026-12-01', 'Widget', 'A', 5, 10, 50, 1, 5, 30, 0, 0, 25, 250, 12.5, 0)
            """))

        with engine.connect() as conn:
            product = conn.execute(text("SELECT * FROM vw_dim_product")).mappings().one()
            warehouse = conn.execute(text("SELECT * FROM vw_dim_warehouse")).mappings().one()
            sale = conn.execute(text("SELECT * FROM vw_fact_sales")).mappings().one()
            stock = conn.execute(text("SELECT * FROM vw_fact_inventory")).mappings().one()
            economics = conn.execute(text("SELECT * FROM vw_inventory_economics")).mappings().one()

        assert product["product_name"] == "Widget"
        assert warehouse["warehouse_name"] == "Main warehouse"
        assert sale["gross_profit"] == 20
        assert sale["warehouse_name"] == "Main warehouse"
        assert stock["inventory_value"] == 50
        assert economics["excess_stock_value"] == 0
    finally:
        engine.dispose()
