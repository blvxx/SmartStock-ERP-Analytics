"""Correct current forecast evaluation for not-yet-observed dates.

Revision ID: 20261205_0015
Revises: 20261205_0014
"""
from alembic import op

revision = "20261205_0015"
down_revision = "20261205_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP VIEW vw_forecast_vs_actual")
    op.execute("""
        CREATE VIEW vw_forecast_vs_actual AS
        SELECT CAST(f.date AS VARCHAR(10)) AS date_key, f.product_id,
               f.date AS forecast_date, f.model, f.forecast_quantity,
               CASE
                 WHEN f.date <= (SELECT MAX(date) FROM sales)
                 THEN COALESCE(a.actual_quantity, 0)
                 ELSE NULL
               END AS actual_quantity,
               CASE
                 WHEN f.date <= (SELECT MAX(date) FROM sales)
                 THEN ABS(f.forecast_quantity - COALESCE(a.actual_quantity, 0))
                 ELSE NULL
               END AS absolute_error,
               CASE
                 WHEN f.date <= (SELECT MAX(date) FROM sales)
                      AND COALESCE(a.actual_quantity, 0) <> 0
                 THEN ABS(f.forecast_quantity - a.actual_quantity) / ABS(a.actual_quantity)
                 ELSE NULL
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
    op.execute("DROP VIEW vw_forecast_vs_actual")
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
