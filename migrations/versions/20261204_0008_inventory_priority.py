"""Add SKU-level inventory priority mart.

Revision ID: 20261204_0008
Revises: 20261204_0007
"""
from alembic import op
import sqlalchemy as sa

revision = "20261204_0008"
down_revision = "20261204_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "inventory_priority",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("revenue", sa.Float()),
        sa.Column("gross_profit", sa.Float()),
        sa.Column("revenue_abc", sa.String(1)),
        sa.Column("profit_abc", sa.String(1)),
        sa.Column("xyz_class", sa.String(1)),
        sa.Column("monthly_mean_demand", sa.Float()),
        sa.Column("demand_cv", sa.Float()),
        sa.Column("inventory_value", sa.Float()),
        sa.Column("excess_stock_value", sa.Float()),
        sa.Column("shortage_value", sa.Float()),
        sa.Column("stockout_exposure_value", sa.Float()),
        sa.Column("priority", sa.String(2), nullable=False),
        sa.Column("priority_reason", sa.Text(), nullable=False),
    )
    op.create_index("ix_inventory_priority_level", "inventory_priority", ["priority"])
    op.create_index("ix_inventory_priority_exposure", "inventory_priority", ["stockout_exposure_value"])


def downgrade() -> None:
    op.drop_index("ix_inventory_priority_exposure", table_name="inventory_priority")
    op.drop_index("ix_inventory_priority_level", table_name="inventory_priority")
    op.drop_table("inventory_priority")
