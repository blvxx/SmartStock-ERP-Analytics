"""Add inventory movement and forecast accuracy history views.

Revision ID: 20261205_0013
Revises: 20261205_0012
"""
from alembic import op
import sqlalchemy as sa

revision = "20261205_0013"
down_revision = "20261205_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forecast_evaluation_history",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("model", sa.String(64), primary_key=True),
        sa.Column("folds", sa.Integer()), sa.Column("mae", sa.Float()),
        sa.Column("rmse", sa.Float()), sa.Column("wape", sa.Float()),
    )
    op.create_index(
        "ix_forecast_evaluation_history_model_date",
        "forecast_evaluation_history", ["model", "snapshot_date"],
    )
    op.execute("""
        CREATE VIEW vw_inventory_snapshot_trends AS
        SELECT snapshot_date, CAST(snapshot_date AS VARCHAR(10)) AS date_key,
               product_id, warehouse_id, stock_quantity, unit_cost,
               stock_quantity * unit_cost AS inventory_value,
               LAG(stock_quantity) OVER (
                   PARTITION BY product_id, warehouse_id ORDER BY snapshot_date
               ) AS previous_stock_quantity,
               stock_quantity - LAG(stock_quantity) OVER (
                   PARTITION BY product_id, warehouse_id ORDER BY snapshot_date
               ) AS stock_quantity_change,
               (stock_quantity - LAG(stock_quantity) OVER (
                   PARTITION BY product_id, warehouse_id ORDER BY snapshot_date
               )) * unit_cost AS estimated_stock_value_change
        FROM inventory
    """)
    op.execute("""
        CREATE VIEW vw_forecast_accuracy_history AS
        SELECT CAST(snapshot_date AS VARCHAR(10)) AS date_key,
               snapshot_date, product_id, model, folds, mae, rmse, wape
        FROM forecast_evaluation_history
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS vw_forecast_accuracy_history")
    op.execute("DROP VIEW IF EXISTS vw_inventory_snapshot_trends")
    op.drop_index("ix_forecast_evaluation_history_model_date", table_name="forecast_evaluation_history")
    op.drop_table("forecast_evaluation_history")
