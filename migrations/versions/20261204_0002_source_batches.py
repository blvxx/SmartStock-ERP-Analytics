"""Add content-addressed source batch registry.

Revision ID: 20261204_0002
Revises: 20261204_0001
"""
import sqlalchemy as sa
from alembic import op

revision = "20261204_0002"
down_revision = "20261204_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_batches",
        sa.Column("batch_id", sa.String(length=36), primary_key=True),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_manifest", sa.JSON(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivery_count", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("manifest_sha256", name="uq_source_batches_manifest_sha256"),
    )
    op.add_column("etl_runs", sa.Column("source_batch_id", sa.String(length=36), nullable=True))
    op.add_column(
        "etl_runs",
        sa.Column("duplicate_delivery", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    # Keep source lineage and delivery history even when rolling back application code.
    pass
