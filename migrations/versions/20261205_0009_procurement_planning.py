"""Add supplier inputs and procurement proposal mart.

Revision ID: 20261205_0009
Revises: 20261204_0008
"""
from alembic import op
import sqlalchemy as sa

revision = "20261205_0009"
down_revision = "20261204_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('etl_runs', sa.Column('procurement_rows', sa.Integer()))
    op.add_column('etl_runs', sa.Column('procurement_value', sa.Float()))
    op.add_column('etl_runs', sa.Column('procurement_budget_blocked_rows', sa.Integer()))
    op.add_column('etl_runs', sa.Column('supplier_terms_rows', sa.Integer()))
    op.add_column('etl_runs', sa.Column('open_purchase_order_lines', sa.Integer()))
    op.create_table(
        "supplier_terms",
        sa.Column("supplier_id", sa.String(128), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("min_order_qty", sa.Float(), nullable=False),
        sa.Column("pack_multiple", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Float(), nullable=False),
        sa.Column("lead_time_days", sa.Float(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_supplier_terms_product", "supplier_terms", ["product_id", "active"])
    op.create_table(
        "open_purchase_orders",
        sa.Column("purchase_order_id", sa.String(128), primary_key=True),
        sa.Column("line_number", sa.Integer(), primary_key=True),
        sa.Column("supplier_id", sa.String(128)),
        sa.Column("product_id", sa.String(128), nullable=False),
        sa.Column("warehouse_id", sa.String(128), nullable=False),
        sa.Column("ordered_qty", sa.Float(), nullable=False),
        sa.Column("received_qty", sa.Float(), nullable=False),
        sa.Column("expected_receipt_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
    )
    op.create_index("ix_open_po_product_warehouse_date", "open_purchase_orders", ["product_id", "warehouse_id", "expected_receipt_date"])
    op.create_table(
        "procurement_plan",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("product_name", sa.String(255)),
        sa.Column("supplier_id", sa.String(128)),
        sa.Column("priority", sa.String(2)),
        sa.Column("snapshot_date", sa.Date()),
        sa.Column("current_stock", sa.Float()),
        sa.Column("suggested_order_qty", sa.Integer()),
        sa.Column("inbound_qty", sa.Float()),
        sa.Column("overdue_inbound_qty", sa.Float()),
        sa.Column("net_requirement", sa.Float()),
        sa.Column("min_order_qty", sa.Float()),
        sa.Column("pack_multiple", sa.Integer()),
        sa.Column("unit_cost", sa.Float()),
        sa.Column("lead_time_days", sa.Float()),
        sa.Column("order_qty", sa.Integer()),
        sa.Column("order_value", sa.Float()),
        sa.Column("budget_status", sa.String(32)),
        sa.Column("budget_remaining", sa.Float()),
        sa.Column("decision_reason", sa.Text()),
    )
    op.create_index("ix_procurement_plan_priority", "procurement_plan", ["priority", "budget_status"])
    op.create_index("ix_procurement_plan_value", "procurement_plan", ["order_value"])


def downgrade() -> None:
    op.drop_index("ix_procurement_plan_value", table_name="procurement_plan")
    op.drop_index("ix_procurement_plan_priority", table_name="procurement_plan")
    op.drop_table("procurement_plan")
    op.drop_index("ix_open_po_product_warehouse_date", table_name="open_purchase_orders")
    op.drop_table("open_purchase_orders")
    op.drop_index("ix_supplier_terms_product", table_name="supplier_terms")
    op.drop_table("supplier_terms")
    op.drop_column("etl_runs", "open_purchase_order_lines")
    op.drop_column("etl_runs", "supplier_terms_rows")
    op.drop_column("etl_runs", "procurement_budget_blocked_rows")
    op.drop_column("etl_runs", "procurement_value")
    op.drop_column("etl_runs", "procurement_rows")