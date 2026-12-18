"""Bind external model consent to each uploaded material version."""

import sqlalchemy as sa
from alembic import op

revision = "0009_model_processing_consent"
down_revision = "0008_deletion_stages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("materials") as batch:
        batch.add_column(sa.Column("model_processing_provider_label", sa.String(length=160), nullable=True))
        batch.add_column(sa.Column("model_processing_notice_version", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("model_processing_consented_at", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("materials") as batch:
        batch.drop_column("model_processing_consented_at")
        batch.drop_column("model_processing_notice_version")
        batch.drop_column("model_processing_provider_label")
