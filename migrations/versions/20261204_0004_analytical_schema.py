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


def _create_preserving_legacy(name: str, *columns) -> None:
    """Replace pandas-created legacy tables while retaining their rows as a backup."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(name):
        op.create_table(name, *columns)
        return

    legacy_name = f"_legacy_0004_{name}"
    if inspector.has_table(legacy_name):
        raise RuntimeError(f"Refusing to overwrite existing migration backup: {legacy_name}")
    old_columns = {column["name"] for column in inspector.get_columns(name)}
    old_indexes = inspector.get_indexes(name)
    old_primary_key = inspector.get_pk_constraint(name)
    op.rename_table(name, legacy_name)
    # Index names are schema-global on PostgreSQL; drop legacy indexes/PK after
    # rename so the new versioned table can own its primary and unique indexes.
    for index in old_indexes:
        if index["name"] == old_primary_key.get("name") or index.get("duplicates_constraint"):
            continue
        op.drop_index(index["name"], table_name=legacy_name)
    if bind.dialect.name == "postgresql" and old_primary_key.get("name"):
        op.drop_constraint(old_primary_key["name"], legacy_name, type_="primary")
    op.create_table(name, *columns)
    new_columns = {column.name for column in columns if isinstance(column, sa.Column)}
    shared = sorted(old_columns & new_columns)
    if shared:
        targets = ", ".join(f'"{column}"' for column in shared)
        expressions = []
        for column in shared:
            quoted_column = f'"{column}"'
            if column == "source_line_number":
                expressions.append(f'CAST({quoted_column} AS INTEGER)')
            elif column in {"date", "snapshot_date"} and bind.dialect.name == "sqlite":
                expressions.append(f'SUBSTR({quoted_column}, 1, 10)')
            elif column in {"date", "snapshot_date"}:
                expressions.append(f'CAST({quoted_column} AS DATE)')
            else:
                expressions.append(quoted_column)
        selected = ", ".join(expressions)
        op.execute(sa.text(
            f'INSERT INTO "{name}" ({targets}) SELECT {selected} FROM "{legacy_name}"'
        ))


def upgrade() -> None:
    _create_preserving_legacy(
        "products",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("product_name", sa.String(255)),
        sa.Column("category", sa.String(255)),
        sa.Column("unit", sa.String(32)),
        sa.Column("unit_cost", sa.Float()),
        sa.Column("lead_time_days", sa.Integer()),
    )
    _create_preserving_legacy(
        "warehouses",
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_name", sa.String(255)),
    )
    _create_preserving_legacy(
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
    _create_preserving_legacy(
        "inventory",
        sa.Column("snapshot_date", sa.Date(), primary_key=True),
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("warehouse_id", sa.String(128), primary_key=True),
        sa.Column("stock_quantity", sa.Float()),
        sa.Column("unit_cost", sa.Float()),
    )
    _create_preserving_legacy(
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
    _create_preserving_legacy(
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
    _create_preserving_legacy(
        "demand_forecasts",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("forecast_quantity", sa.Float()),
        sa.Column("model", sa.String(64)),
        sa.Column("validation_wape", sa.Float()),
    )
    _create_preserving_legacy(
        "forecast_evaluation",
        sa.Column("product_id", sa.String(128), primary_key=True),
        sa.Column("model", sa.String(64), primary_key=True),
        sa.Column("folds", sa.Integer()),
        sa.Column("mae", sa.Float()),
        sa.Column("rmse", sa.Float()),
        sa.Column("wape", sa.Float()),
    )
    _create_preserving_legacy(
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
    op.create_index("ix_sales_date_product", "sales", ["date", "product_id"])
    op.create_index("ix_sales_warehouse_date", "sales", ["warehouse_id", "date"])
    op.create_index(
        "ix_inventory_product_warehouse_date",
        "inventory",
        ["product_id", "warehouse_id", "snapshot_date"],
    )
    op.create_index(
        "ix_replenishment_stockout",
        "replenishment",
        ["stockout_risk", "warehouse_id"],
    )
    op.create_index(
        "ix_demand_forecasts_date_product",
        "demand_forecasts",
        ["date", "product_id"],
    )
    op.create_index("ix_quality_rejects_source_table", "quality_rejects", ["source_table"])


def downgrade() -> None:
    # Preserve source and analytical history on rollback; use a forward repair migration.
    pass
