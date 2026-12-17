"""Save evidence-backed focus extraction and confirmation snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0004_focus_points"
down_revision = "0003_blueprints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "focus_versions",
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
        sa.Column(
            "blueprint_version_id",
            sa.String(length=36),
            sa.ForeignKey("blueprint_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("exam_scope", sa.Text(), nullable=False),
        sa.Column("material_version_ids", sa.JSON(), nullable=False),
        sa.Column("gaps", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("course_id", "version", name="uq_focus_course_version"),
    )
    op.create_index("ix_focus_versions_course_id", "focus_versions", ["course_id"])
    op.create_index("ix_focus_versions_user_id", "focus_versions", ["user_id"])
    op.create_index("ix_focus_versions_status", "focus_versions", ["status"])
    op.create_index("ix_focus_versions_course_status", "focus_versions", ["course_id", "status"])
    op.create_table(
        "focus_points",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "focus_version_id",
            sa.String(length=36),
            sa.ForeignKey("focus_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("chapter", sa.String(length=240), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("applicable_question_types", sa.JSON(), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("confirmation_status", sa.String(length=24), nullable=False),
        sa.Column("teacher_confirmation", sa.Boolean(), nullable=False),
        sa.Column("validation_errors", sa.JSON(), nullable=False),
    )
    op.create_index("ix_focus_points_focus_version_id", "focus_points", ["focus_version_id"])
    op.create_index(
        "ix_focus_points_version_status",
        "focus_points",
        ["focus_version_id", "confirmation_status"],
    )
    op.create_table(
        "focus_evidence_snapshots",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "focus_point_id",
            sa.String(length=36),
            sa.ForeignKey("focus_points.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_chunk_id",
            sa.String(length=36),
            sa.ForeignKey("source_chunks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("material_name", sa.String(length=255), nullable=False),
        sa.Column("unit_key", sa.String(length=128), nullable=False),
        sa.Column("location", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.UniqueConstraint(
            "focus_point_id", "source_chunk_id", name="uq_focus_evidence_point_source"
        ),
    )
    op.create_index(
        "ix_focus_evidence_snapshots_focus_point_id",
        "focus_evidence_snapshots",
        ["focus_point_id"],
    )
    op.create_index(
        "ix_focus_evidence_snapshots_source_chunk_id",
        "focus_evidence_snapshots",
        ["source_chunk_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_focus_evidence_snapshots_source_chunk_id", table_name="focus_evidence_snapshots"
    )
    op.drop_index(
        "ix_focus_evidence_snapshots_focus_point_id", table_name="focus_evidence_snapshots"
    )
    op.drop_table("focus_evidence_snapshots")
    op.drop_index("ix_focus_points_version_status", table_name="focus_points")
    op.drop_index("ix_focus_points_focus_version_id", table_name="focus_points")
    op.drop_table("focus_points")
    op.drop_index("ix_focus_versions_course_status", table_name="focus_versions")
    op.drop_index("ix_focus_versions_status", table_name="focus_versions")
    op.drop_index("ix_focus_versions_user_id", table_name="focus_versions")
    op.drop_index("ix_focus_versions_course_id", table_name="focus_versions")
    op.drop_table("focus_versions")
