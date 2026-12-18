"""Track idempotent deletion stages, retry leases, and the 24-hour SLA."""

import sqlalchemy as sa
from alembic import op

revision = "0008_deletion_stages"
down_revision = "0007_review_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("deletion_tombstones") as batch:
        batch.add_column(sa.Column("deadline_at", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"))
        batch.add_column(sa.Column("warned_23h_at", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("sla_breached_at", sa.Integer(), nullable=True))
        batch.create_index("ix_deletion_tombstones_status", ["status"])
    op.execute("UPDATE deletion_tombstones SET deadline_at = requested_at + 86400")
    with op.batch_alter_table("deletion_tombstones") as batch:
        batch.alter_column("deadline_at", server_default=None)
        batch.alter_column("status", server_default=None)

    with op.batch_alter_table("deletion_outbox") as batch:
        batch.add_column(sa.Column("updated_at", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("locked_by", sa.String(length=160), nullable=True))
        batch.add_column(sa.Column("lock_expires_at", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("last_error_code", sa.String(length=64), nullable=True))
    op.execute("UPDATE deletion_outbox SET updated_at = created_at")
    with op.batch_alter_table("deletion_outbox") as batch:
        batch.alter_column("updated_at", server_default=None)

    op.create_table(
        "deletion_stages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("deletion_id", sa.String(length=36), sa.ForeignKey("deletion_tombstones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("items_deleted", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("started_at", sa.Integer(), nullable=True),
        sa.Column("completed_at", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("deletion_id", "stage", name="uq_deletion_stage_name"),
    )
    op.create_index("ix_deletion_stages_deletion_id", "deletion_stages", ["deletion_id"])
    op.create_index("ix_deletion_stages_stage", "deletion_stages", ["stage"])
    op.create_index("ix_deletion_stages_status", "deletion_stages", ["status"])


def downgrade() -> None:
    op.drop_index("ix_deletion_stages_status", table_name="deletion_stages")
    op.drop_index("ix_deletion_stages_stage", table_name="deletion_stages")
    op.drop_index("ix_deletion_stages_deletion_id", table_name="deletion_stages")
    op.drop_table("deletion_stages")
    with op.batch_alter_table("deletion_outbox") as batch:
        batch.drop_column("last_error_code")
        batch.drop_column("lock_expires_at")
        batch.drop_column("locked_by")
        batch.drop_column("updated_at")
    with op.batch_alter_table("deletion_tombstones") as batch:
        batch.drop_index("ix_deletion_tombstones_status")
        batch.drop_column("sla_breached_at")
        batch.drop_column("warned_23h_at")
        batch.drop_column("status")
        batch.drop_column("deadline_at")
