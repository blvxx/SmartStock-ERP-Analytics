"""Add Power BI-friendly semantic views.

Revision ID: 20261204_0007
Revises: 20261204_0006
"""
from alembic import op

revision = "20261204_0007"
down_revision = "20261204_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE VIEW vw_dim_product AS
        SELECT product_id, product_name, category, unit, unit_cost, lead_time_days
        FROM products
    """)
    op.execute("""
        CREATE VIEW vw_dim_warehouse AS
        SELECT warehouse_id, warehouse_name
        FROM warehouses
    """)
    op.execute("""
        CREATE VIEW vw_fact_sales AS
        SELECT
            s.source_document_id,
            s.source_line_number,
            s.date,
            s.month,
            s.product_id,
            p.product_name,
            p.category,
            s.warehouse_id,
            w.warehouse_name,
            s.operation_type,
            s.quantity,
            s.revenue,
            s.cost,
            s.gross_profit,
            s.gross_margin
        FROM sales s
        LEFT JOIN products p ON p.product_id = s.product_id
        LEFT JOIN warehouses w ON w.warehouse_id = s.warehouse_id
    """)
    op.execute("""
        CREATE VIEW vw_fact_inventory AS
        SELECT
            i.snapshot_date,
            i.product_id,
            p.product_name,
            p.category,
            i.warehouse_id,
            w.warehouse_name,
            i.stock_quantity,
            i.unit_cost,
            i.stock_quantity * i.unit_cost AS inventory_value
        FROM inventory i
        LEFT JOIN products p ON p.product_id = i.product_id
        LEFT JOIN warehouses w ON w.warehouse_id = i.warehouse_id
    """)
    op.execute("""
        CREATE VIEW vw_inventory_economics AS
        SELECT
            e.product_id,
            e.product_name,
            e.category,
            e.warehouse_id,
            e.snapshot_date,
            e.current_stock,
            e.unit_cost,
            e.inventory_value,
            e.avg_daily_demand,
            e.days_of_cover,
            e.target_stock_units,
            e.excess_stock_units,
            e.excess_stock_value,
            e.shortage_units,
            e.shortage_value,
            e.annual_holding_cost_estimate,
            e.stockout_exposure_value
        FROM inventory_economics e
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS vw_inventory_economics")
    op.execute("DROP VIEW IF EXISTS vw_fact_inventory")
    op.execute("DROP VIEW IF EXISTS vw_fact_sales")
    op.execute("DROP VIEW IF EXISTS vw_dim_warehouse")
    op.execute("DROP VIEW IF EXISTS vw_dim_product")
