"""Create ETL audit table.

Revision ID: 20261204_0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "20261204_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep this initial revision frozen: later model changes belong in new revisions.
    op.create_table(
        "etl_runs",
        sa.Column("run_id", sa.String(length=36), primary_key=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_manifest", sa.JSON(), nullable=False),
        sa.Column("source_rows", sa.Integer(), nullable=True),
        sa.Column("accepted_rows", sa.Integer(), nullable=True),
        sa.Column("rejected_rows", sa.Integer(), nullable=True),
        sa.Column("products", sa.Integer(), nullable=True),
        sa.Column("replenishment_rows", sa.Integer(), nullable=True),
        sa.Column("forecast_rows", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    # Preserve operational audit history; dropping it would be destructive.
    pass
