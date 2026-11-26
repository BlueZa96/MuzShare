"""Associate a selected source with its download."""

import sqlalchemy as sa
from alembic import op

revision = "c9e8f7a62140"
down_revision = "b7c94f21d602"
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table("preferred_sources") as batch:
        batch.add_column(sa.Column("download_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("track_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("download_required", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.create_foreign_key("fk_preferred_source_download", "download_items", ["download_id"], ["id"], ondelete="SET NULL")
        batch.create_foreign_key("fk_preferred_source_track", "tracks", ["track_id"], ["id"], ondelete="SET NULL")


def downgrade():
    with op.batch_alter_table("preferred_sources") as batch:
        batch.drop_column("download_required")
        batch.drop_constraint("fk_preferred_source_track", type_="foreignkey")
        batch.drop_column("track_id")
        batch.drop_constraint("fk_preferred_source_download", type_="foreignkey")
        batch.drop_column("download_id")
