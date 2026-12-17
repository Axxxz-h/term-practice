"""Save validated and draft blueprint snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0003_blueprints"
down_revision = "0002_materials_chunks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "blueprint_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "course_id",
            sa.String(length=36),
            sa.ForeignKey("courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("validation", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("course_id", "version", name="uq_blueprint_course_version"),
    )
    op.create_index("ix_blueprint_versions_course_id", "blueprint_versions", ["course_id"])
    op.create_index("ix_blueprint_versions_user_id", "blueprint_versions", ["user_id"])
    op.create_index("ix_blueprint_versions_status", "blueprint_versions", ["status"])


def downgrade() -> None:
    op.drop_index("ix_blueprint_versions_status", table_name="blueprint_versions")
    op.drop_index("ix_blueprint_versions_user_id", table_name="blueprint_versions")
    op.drop_index("ix_blueprint_versions_course_id", table_name="blueprint_versions")
    op.drop_table("blueprint_versions")
