"""Persist privacy-safe source schema drift summaries.

Revision ID: 20261218_0016
Revises: 20261205_0015
"""

import sqlalchemy as sa
from alembic import op

revision = "20261218_0016"
down_revision = "20261205_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "etl_runs",
        sa.Column("schema_drift", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("etl_runs", "schema_drift")
