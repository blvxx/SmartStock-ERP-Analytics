"""Create versioned source and analytical tables.

Revision ID: 20261204_0004
Revises: 20261204_0003
"""
import sqlalchemy as sa
from alembic import op

revision = "20261204_0004"
down_revision = "20261204_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("product_name", sa.String(255)),
        sa.Column("category", sa.String(255)),
        sa.Column("unit", sa.String(32)),
        sa.Column("unit_cost", sa.Float()),
        sa.Column("lead_time_days", sa.Integer()),
    )
    op.create_table(
        "warehouses",
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_name", sa.String(255)),
    )
    op.create_table(
        "sales",
        sa.Column("source_document_id", sa.String(255), primary_key=True),
        sa.Column("source_line_number", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date()),
        sa.Column("product_id", sa.String(128)),
        sa.Column("warehouse_id", sa.String(128)),
        sa.Column("quantity", sa.Float()),
        sa.Column("revenue", sa.Float()),
        sa.Column("cost", sa.Float()),
        sa.Column("operation_type", sa.String(16)),
        sa.Column("gross_profit", sa.Float()),
        sa.Column("gross_margin", sa.Float()),
        sa.Column("month", sa.String(7)),
    )
    op.create_table(
        "inventory",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("stock_quantity", sa.Float()),
        sa.Column("unit_cost", sa.Float()),
    )
    op.create_table(
        "abc_xyz",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("revenue_net", sa.Float()),
        sa.Column("revenue_share", sa.Float()),
        sa.Column("cumulative_share", sa.Float()),
        sa.Column("abc_class", sa.String(1)),
        sa.Column("monthly_mean_demand", sa.Float()),
        sa.Column("demand_cv", sa.Float()),
        sa.Column("xyz_class", sa.String(1)),
        sa.Column("abc_xyz", sa.String(3)),
    )
    op.create_table(
        "replenishment",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("current_stock", sa.Float()),
        sa.Column("snapshot_date", sa.Date()),
        sa.Column("avg_daily_demand", sa.Float()),
        sa.Column("daily_demand_std", sa.Float()),
        sa.Column("product_name", sa.String(255)),
        sa.Column("category", sa.String(255)),
        sa.Column("lead_time_days", sa.Float()),
        sa.Column("safety_stock", sa.Float()),
        sa.Column("reorder_point", sa.Float()),
        sa.Column("stockout_risk", sa.Boolean()),
        sa.Column("suggested_order_qty", sa.Integer()),
        sa.Column("stock_status", sa.String(32)),
    )
    op.create_table(
        "demand_forecasts",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("forecast_quantity", sa.Float()),
        sa.Column("model", sa.String(64)),
        sa.Column("validation_wape", sa.Float()),
    )
    op.create_table(
        "forecast_evaluation",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("model", sa.String(64), primary_key=True),
        sa.Column("folds", sa.Integer()),
        sa.Column("mae", sa.Float()),
        sa.Column("rmse", sa.Float()),
        sa.Column("wape", sa.Float()),
    )
    op.create_table(
        "quality_rejects",
        sa.Column("reject_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source_table", sa.String(32)),
        sa.Column("reject_reason", sa.Text()),
        sa.Column("source_document_id", sa.String(255)),
        sa.Column("source_line_number", sa.Float()),
        sa.Column("date", sa.Date()),
        sa.Column("product_id", sa.String(128)),
        sa.Column("warehouse_id", sa.String(128)),
        sa.Column("quantity", sa.Float()),
        sa.Column("revenue", sa.Float()),
        sa.Column("cost", sa.Float()),
        sa.Column("operation_type", sa.String(16)),
        sa.Column("product_name", sa.String(255)),
        sa.Column("category", sa.String(255)),
        sa.Column("unit", sa.String(32)),
        sa.Column("unit_cost", sa.Float()),
        sa.Column("lead_time_days", sa.Float()),
        sa.Column("warehouse_name", sa.String(255)),
        sa.Column("snapshot_date", sa.Date()),
        sa.Column("stock_quantity", sa.Float()),
    )


def downgrade() -> None:
    # Preserve source and analytical history on rollback; use a forward repair migration.
    pass
