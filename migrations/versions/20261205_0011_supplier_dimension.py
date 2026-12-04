"""Add supplier dimension to the Power BI reporting layer.

Revision ID: 20261205_0011
Revises: 20261205_0010
"""
from alembic import op

revision = "20261205_0011"
down_revision = "20261205_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Supplier source contract currently provides IDs and commercial terms,
    # but no descriptive supplier master attributes.
    op.execute("""
        CREATE VIEW vw_dim_supplier AS
        SELECT supplier_id
        FROM supplier_terms
        WHERE supplier_id IS NOT NULL AND supplier_id <> ''
        UNION
        SELECT supplier_id
        FROM procurement_plan
        WHERE supplier_id IS NOT NULL AND supplier_id <> ''
    """)


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS vw_dim_supplier")
