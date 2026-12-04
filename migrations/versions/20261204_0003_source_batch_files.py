"""Persist immutable source file payloads for each registered batch.

Revision ID: 20261204_0003
Revises: 20261204_0002
"""
import sqlalchemy as sa
from alembic import op

revision = "20261204_0003"
down_revision = "20261204_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_batch_files",
        sa.Column("batch_id", sa.String(length=36), primary_key=True),
        sa.Column("file_name", sa.String(length=255), primary_key=True),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["source_batches.batch_id"], name="fk_source_batch_files_batch_id"),
    )
    op.create_index(
        "ix_source_batch_files_sha256",
        "source_batch_files",
        ["sha256"],
        unique=False,
    )


def downgrade() -> None:
    # Preserve archived source evidence; rollback must not erase audit payloads.
    pass
