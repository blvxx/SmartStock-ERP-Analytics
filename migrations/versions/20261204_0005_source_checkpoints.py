"""Add monotonic per-source extraction checkpoints.

Revision ID: 20261204_0005
Revises: 20261204_0004
"""
import sqlalchemy as sa
from alembic import op

revision = "20261204_0005"
down_revision = "20261204_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("etl_runs", sa.Column("source_name", sa.String(length=128), nullable=True))
    op.add_column("etl_runs", sa.Column("source_watermark", sa.String(length=64), nullable=True))
    op.create_table(
        "source_checkpoints",
        sa.Column("source_name", sa.String(length=128), primary_key=True),
        sa.Column("watermark_value", sa.String(length=64), nullable=False),
        sa.Column("batch_id", sa.String(length=36), sa.ForeignKey("source_batches.batch_id"), nullable=False),
        sa.Column("etl_run_id", sa.String(length=36), sa.ForeignKey("etl_runs.run_id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    # Preserve cursor history; roll back application code with a forward repair if needed.
    pass
