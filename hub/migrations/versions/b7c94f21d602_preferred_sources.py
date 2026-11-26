"""Administrator-selected source for a catalog track."""

import sqlalchemy as sa
from alembic import op

revision = "b7c94f21d602"
down_revision = "a1b64e29d703"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "preferred_sources",
        sa.Column("ref", sa.String(255), primary_key=True),
        sa.Column("candidate", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("preferred_sources")
