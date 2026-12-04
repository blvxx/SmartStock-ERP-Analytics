"""Publish a conformed Power BI star-schema reporting layer.

Revision ID: 20261205_0010
Revises: 20261205_0009
"""
from alembic import op

revision = "20261205_0010"
down_revision = "20261205_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Date keys are ISO-8601 strings (YYYY-MM-DD) to remain portable across
    # SQLite and PostgreSQL without dialect-specific date formatting.
    op.execute("""
        CREATE VIEW vw_dim_date AS
        SELECT
            calendar_date AS date_key,
            calendar_date,
            CAST(SUBSTR(calendar_date, 1, 4) AS INTEGER) AS calendar_year,
            CAST(SUBSTR(calendar_date, 6, 2) AS INTEGER) AS month_number,
            CAST(SUBSTR(calendar_date, 9, 2) AS INTEGER) AS day_of_month,
            SUBSTR(calendar_date, 1, 7) AS year_month,
            CASE
                WHEN CAST(SUBSTR(calendar_date, 6, 2) AS INTEGER) BETWEEN 1 AND 3 THEN 1
                WHEN CAST(SUBSTR(calendar_date, 6, 2) AS INTEGER) BETWEEN 4 AND 6 THEN 2
                WHEN CAST(SUBSTR(calendar_date, 6, 2) AS INTEGER) BETWEEN 7 AND 9 THEN 3
                ELSE 4
            END AS calendar_quarter
        FROM (
            SELECT CAST(date AS VARCHAR(10)) AS calendar_date FROM sales WHERE date IS NOT NULL
            UNION
            SELECT CAST(snapshot_date AS VARCHAR(10)) FROM inventory WHERE snapshot_date IS NOT NULL
            UNION
            SELECT CAST(snapshot_date AS VARCHAR(10)) FROM replenishment WHERE snapshot_date IS NOT NULL
            UNION
            SELECT CAST(date AS VARCHAR(10)) FROM demand_forecasts WHERE date IS NOT NULL
            UNION
            SELECT CAST(snapshot_date AS VARCHAR(10)) FROM procurement_plan WHERE snapshot_date IS NOT NULL
        ) observed_dates
    """)
    op.execute("""
        CREATE VIEW vw_star_fact_sales AS
        SELECT
            CAST(s.date AS VARCHAR(10)) AS date_key,
            s.source_document_id,
            s.source_line_number,
            s.product_id,
            s.warehouse_id,
            s.operation_type,
            s.quantity,
            s.revenue,
            s.cost,
            s.gross_profit,
            s.gross_margin
        FROM sales s
    """)
    op.execute("""
        CREATE VIEW vw_star_fact_inventory AS
        SELECT
            CAST(i.snapshot_date AS VARCHAR(10)) AS date_key,
            i.snapshot_date,
            i.product_id,
            i.warehouse_id,
            i.stock_quantity,
            i.unit_cost,
            i.stock_quantity * i.unit_cost AS inventory_value
        FROM inventory i
    """)
    op.execute("""
        CREATE VIEW vw_star_fact_replenishment AS
        SELECT
            CAST(r.snapshot_date AS VARCHAR(10)) AS date_key,
            r.product_id,
            r.warehouse_id,
            r.current_stock,
            r.avg_daily_demand,
            r.daily_demand_std,
            r.lead_time_days,
            r.safety_stock,
            r.reorder_point,
            r.stockout_risk,
            r.suggested_order_qty,
            r.stock_status
        FROM replenishment r
    """)
    op.execute("""
        CREATE VIEW vw_star_fact_forecast AS
        SELECT
            CAST(f.date AS VARCHAR(10)) AS date_key,
            f.product_id,
            f.date AS forecast_date,
            f.forecast_quantity,
            f.model,
            f.validation_wape
        FROM demand_forecasts f
    """)
    op.execute("""
        CREATE VIEW vw_star_fact_procurement AS
        SELECT
            CAST(p.snapshot_date AS VARCHAR(10)) AS date_key,
            p.product_id,
            p.warehouse_id,
            p.supplier_id,
            p.priority,
            p.current_stock,
            p.suggested_order_qty,
            p.inbound_qty,
            p.overdue_inbound_qty,
            p.net_requirement,
            p.order_qty,
            p.unit_cost,
            p.order_value,
            p.budget_status,
            p.budget_remaining
        FROM procurement_plan p
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS vw_star_fact_procurement")
    op.execute("DROP VIEW IF EXISTS vw_star_fact_forecast")
    op.execute("DROP VIEW IF EXISTS vw_star_fact_replenishment")
    op.execute("DROP VIEW IF EXISTS vw_star_fact_inventory")
    op.execute("DROP VIEW IF EXISTS vw_star_fact_sales")
    op.execute("DROP VIEW IF EXISTS vw_dim_date")
