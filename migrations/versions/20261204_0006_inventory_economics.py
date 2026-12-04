"""Add inventory economics mart.

Revision ID: 20261204_0006
Revises: 20261204_0005
"""
import sqlalchemy as sa
from alembic import op

revision = "20261204_0006"
down_revision = "20261204_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "inventory_economics",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("snapshot_date", sa.Date()),
        sa.Column("product_name", sa.String(255)),
        sa.Column("category", sa.String(255)),
        sa.Column("current_stock", sa.Float()),
        sa.Column("unit_cost", sa.Float()),
        sa.Column("inventory_value", sa.Float()),
        sa.Column("avg_daily_demand", sa.Float()),
        sa.Column("days_of_cover", sa.Float()),
        sa.Column("target_stock_units", sa.Float()),
        sa.Column("excess_stock_units", sa.Float()),
        sa.Column("excess_stock_value", sa.Float()),
        sa.Column("shortage_units", sa.Float()),
        sa.Column("shortage_value", sa.Float()),
        sa.Column("annual_holding_cost_estimate", sa.Float()),
        sa.Column("stockout_exposure_value", sa.Float()),
    )
    op.create_index("ix_inventory_economics_excess", "inventory_economics", ["excess_stock_value"])
    op.create_index("ix_inventory_economics_exposure", "inventory_economics", ["stockout_exposure_value"])


def downgrade() -> None:
    # Preserve analytical snapshots during rollback; use a forward repair migration.
    pass
