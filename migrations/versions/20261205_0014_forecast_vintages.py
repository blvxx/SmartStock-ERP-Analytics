"""Store immutable forecast vintages by ETL run.

Revision ID: 20261205_0014
Revises: 20261205_0013
"""
from alembic import op
import sqlalchemy as sa

revision = "20261205_0014"
down_revision = "20261205_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forecast_vintages",
        sa.Column("etl_run_id", sa.String(36), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("forecast_date", sa.Date(), primary_key=True),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("forecast_quantity", sa.Float(), nullable=False),
        sa.Column("validation_wape", sa.Float()),
    )
    op.create_index(
        "ix_forecast_vintages_product_date",
        "forecast_vintages", ["product_id", "forecast_date"],
    )
    op.create_index(
        "ix_forecast_vintages_snapshot_model",
        "forecast_vintages", ["snapshot_date", "model"],
    )
    op.execute("""
        CREATE VIEW vw_forecast_vintage_vs_actual AS
        SELECT v.etl_run_id, v.snapshot_date,
               CAST(v.snapshot_date AS VARCHAR(10)) AS snapshot_date_key,
               v.product_id, v.forecast_date,
               CAST(v.forecast_date AS VARCHAR(10)) AS date_key,
               v.model, v.forecast_quantity, v.validation_wape,
               CAST(julianday(v.forecast_date) - julianday(v.snapshot_date) AS INTEGER) AS lead_days,
               CASE
                 WHEN v.forecast_date <= (SELECT MAX(date) FROM sales)
                 THEN COALESCE(a.actual_quantity, 0)
                 ELSE NULL
               END AS actual_quantity,
               CASE
                 WHEN v.forecast_date <= (SELECT MAX(date) FROM sales)
                 THEN ABS(v.forecast_quantity - COALESCE(a.actual_quantity, 0))
                 ELSE NULL
               END AS absolute_error,
               CASE
                 WHEN v.forecast_date <= (SELECT MAX(date) FROM sales)
                      AND COALESCE(a.actual_quantity, 0) <> 0
                 THEN ABS(v.forecast_quantity - a.actual_quantity) / ABS(a.actual_quantity)
                 ELSE NULL
               END AS absolute_percentage_error
        FROM forecast_vintages v
        LEFT JOIN (
            SELECT product_id, date, SUM(quantity) AS actual_quantity
            FROM sales
            WHERE UPPER(operation_type) = 'SALE'
            GROUP BY product_id, date
        ) a ON a.product_id = v.product_id AND a.date = v.forecast_date
    """)
    op.execute("""
        CREATE VIEW vw_forecast_vintage_accuracy AS
        SELECT etl_run_id, snapshot_date,
               CAST(snapshot_date AS VARCHAR(10)) AS snapshot_date_key,
               model,
               CASE WHEN lead_days <= 7 THEN 'D01-D07'
                    WHEN lead_days <= 14 THEN 'D08-D14'
                    ELSE 'D15_PLUS' END AS horizon_bucket,
               COUNT(*) AS evaluated_product_days,
               AVG(absolute_error) AS mae,
               SUM(absolute_error) / NULLIF(SUM(actual_quantity), 0) AS wape,
               SUM(actual_quantity) AS actual_units,
               SUM(forecast_quantity) AS forecast_units
        FROM vw_forecast_vintage_vs_actual
        WHERE actual_quantity IS NOT NULL
        GROUP BY etl_run_id, snapshot_date, model,
                 CASE WHEN lead_days <= 7 THEN 'D01-D07'
                      WHEN lead_days <= 14 THEN 'D08-D14'
                      ELSE 'D15_PLUS' END
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS vw_forecast_vintage_accuracy")
    op.execute("DROP VIEW IF EXISTS vw_forecast_vintage_vs_actual")
    op.drop_index("ix_forecast_vintages_snapshot_model", table_name="forecast_vintages")
    op.drop_index("ix_forecast_vintages_product_date", table_name="forecast_vintages")
    op.drop_table("forecast_vintages")
