"""Create ETL audit table.

Revision ID: 20261204_0001
Revises:
"""
from alembic import op

from smartstock.storage import ETL_RUNS

revision = "20261204_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    ETL_RUNS.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    # Preserve operational audit history; dropping it would be destructive.
    pass
