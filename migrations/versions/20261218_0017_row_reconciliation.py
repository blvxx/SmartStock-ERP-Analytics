"""Persist per-entity ETL row reconciliation snapshots.

Revision ID: 20261218_0017
Revises: 20261218_0016
"""

import sqlalchemy as sa
from alembic import op

revision = "20261218_0017"
down_revision = "20261218_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "etl_runs",
        sa.Column("reconciliation", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("etl_runs", "reconciliation")
