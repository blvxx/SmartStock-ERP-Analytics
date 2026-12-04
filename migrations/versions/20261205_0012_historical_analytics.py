"""Persist dated planning and classification snapshots for trend analysis.

Revision ID: 20261205_0012
Revises: 20261205_0011
"""
from alembic import op
import sqlalchemy as sa

revision = "20261205_0012"
down_revision = "20261205_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "replenishment_history",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("current_stock", sa.Float()), sa.Column("avg_daily_demand", sa.Float()),
        sa.Column("daily_demand_std", sa.Float()), sa.Column("product_name", sa.String(255)),
        sa.Column("category", sa.String(255)), sa.Column("lead_time_days", sa.Float()),
        sa.Column("safety_stock", sa.Float()), sa.Column("reorder_point", sa.Float()),
        sa.Column("stockout_risk", sa.Boolean()), sa.Column("suggested_order_qty", sa.Integer()),
        sa.Column("stock_status", sa.String(32)),
    )
    op.create_table(
        "procurement_plan_history",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("product_name", sa.String(255)), sa.Column("supplier_id", sa.String(128)),
        sa.Column("priority", sa.String(2)), sa.Column("current_stock", sa.Float()),
        sa.Column("suggested_order_qty", sa.Integer()), sa.Column("inbound_qty", sa.Float()),
        sa.Column("overdue_inbound_qty", sa.Float()), sa.Column("net_requirement", sa.Float()),
        sa.Column("min_order_qty", sa.Float()), sa.Column("pack_multiple", sa.Integer()),
        sa.Column("unit_cost", sa.Float()), sa.Column("lead_time_days", sa.Float()),
        sa.Column("order_qty", sa.Integer()), sa.Column("order_value", sa.Float()),
        sa.Column("budget_status", sa.String(32)), sa.Column("budget_remaining", sa.Float()),
        sa.Column("decision_reason", sa.Text()),
    )
    op.create_table(
        "inventory_priority_history",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("revenue", sa.Float()), sa.Column("gross_profit", sa.Float()),
        sa.Column("revenue_abc", sa.String(1)), sa.Column("profit_abc", sa.String(1)),
        sa.Column("xyz_class", sa.String(1)), sa.Column("monthly_mean_demand", sa.Float()),
        sa.Column("demand_cv", sa.Float()), sa.Column("inventory_value", sa.Float()),
        sa.Column("excess_stock_value", sa.Float()), sa.Column("shortage_value", sa.Float()),
        sa.Column("stockout_exposure_value", sa.Float()), sa.Column("priority", sa.String(2)),
        sa.Column("priority_reason", sa.Text()),
    )
    op.create_table(
        "abc_xyz_history",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("revenue_net", sa.Float()), sa.Column("revenue_share", sa.Float()),
        sa.Column("cumulative_share", sa.Float()), sa.Column("abc_class", sa.String(1)),
        sa.Column("monthly_mean_demand", sa.Float()), sa.Column("demand_cv", sa.Float()),
        sa.Column("xyz_class", sa.String(1)), sa.Column("abc_xyz", sa.String(3)),
    )
    op.create_index("ix_replenishment_history_product_date", "replenishment_history", ["product_id", "snapshot_date"])
    op.create_index("ix_procurement_history_priority_date", "procurement_plan_history", ["priority", "snapshot_date"])
    op.create_index("ix_inventory_priority_history_level_date", "inventory_priority_history", ["priority", "snapshot_date"])
    op.create_index("ix_abc_xyz_history_product_date", "abc_xyz_history", ["product_id", "snapshot_date"])

    op.execute("""
        CREATE VIEW vw_star_fact_procurement_history AS
        SELECT CAST(snapshot_date AS VARCHAR(10)) AS date_key, snapshot_date,
               product_id, warehouse_id, supplier_id, priority, current_stock,
               suggested_order_qty, inbound_qty, overdue_inbound_qty, net_requirement,
               order_qty, unit_cost, order_value, budget_status, budget_remaining
        FROM procurement_plan_history
    """)
    op.execute("""
        CREATE VIEW vw_star_fact_replenishment_history AS
        SELECT CAST(snapshot_date AS VARCHAR(10)) AS date_key, snapshot_date,
               product_id, warehouse_id, current_stock, avg_daily_demand,
               daily_demand_std, lead_time_days, safety_stock, reorder_point,
               stockout_risk, suggested_order_qty, stock_status
        FROM replenishment_history
    """)
    op.execute("""
        CREATE VIEW vw_star_fact_inventory_priority_history AS
        SELECT CAST(snapshot_date AS VARCHAR(10)) AS date_key, snapshot_date,
               product_id, revenue, gross_profit, revenue_abc, profit_abc, xyz_class,
               monthly_mean_demand, demand_cv, inventory_value, excess_stock_value,
               shortage_value, stockout_exposure_value, priority, priority_reason
        FROM inventory_priority_history
    """)
    op.execute("""
        CREATE VIEW vw_star_fact_abc_xyz_history AS
        SELECT CAST(snapshot_date AS VARCHAR(10)) AS date_key, snapshot_date,
               product_id, revenue_net, revenue_share, cumulative_share,
               abc_class, monthly_mean_demand, demand_cv, xyz_class, abc_xyz
        FROM abc_xyz_history
    """)
    # Forecast rows are compared with actual gross SALE demand only. Actuals
    # are aggregated first to preserve one row per product and forecast date.
    op.execute("""
        CREATE VIEW vw_forecast_vs_actual AS
        SELECT CAST(f.date AS VARCHAR(10)) AS date_key, f.product_id,
               f.date AS forecast_date, f.model, f.forecast_quantity,
               COALESCE(a.actual_quantity, 0) AS actual_quantity,
               ABS(f.forecast_quantity - COALESCE(a.actual_quantity, 0)) AS absolute_error,
               CASE WHEN COALESCE(a.actual_quantity, 0) = 0 THEN NULL
                    ELSE ABS(f.forecast_quantity - a.actual_quantity) / ABS(a.actual_quantity)
               END AS absolute_percentage_error
        FROM demand_forecasts f
        LEFT JOIN (
            SELECT product_id, date, SUM(quantity) AS actual_quantity
            FROM sales
            WHERE UPPER(operation_type) = 'SALE'
            GROUP BY product_id, date
        ) a ON a.product_id = f.product_id AND a.date = f.date
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS vw_forecast_vs_actual")
    op.execute("DROP VIEW IF EXISTS vw_star_fact_abc_xyz_history")
    op.execute("DROP VIEW IF EXISTS vw_star_fact_inventory_priority_history")
    op.execute("DROP VIEW IF EXISTS vw_star_fact_replenishment_history")
    op.execute("DROP VIEW IF EXISTS vw_star_fact_procurement_history")
    op.drop_index("ix_abc_xyz_history_product_date", table_name="abc_xyz_history")
    op.drop_index("ix_inventory_priority_history_level_date", table_name="inventory_priority_history")
    op.drop_index("ix_procurement_history_priority_date", table_name="procurement_plan_history")
    op.drop_index("ix_replenishment_history_product_date", table_name="replenishment_history")
    op.drop_table("abc_xyz_history")
    op.drop_table("inventory_priority_history")
    op.drop_table("procurement_plan_history")
    op.drop_table("replenishment_history")
