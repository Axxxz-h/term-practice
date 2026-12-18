"""Persist idempotent exam builds, validated exam snapshots, and questions."""

import sqlalchemy as sa
from alembic import op

revision = "0005_exams_questions"
down_revision = "0004_focus_points"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exams",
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
            sa.ForeignKey("blueprint_versions.id"),
            nullable=False,
        ),
        sa.Column(
            "focus_version_id",
            sa.String(length=36),
            sa.ForeignKey("focus_versions.id"),
            nullable=False,
        ),
        sa.Column("generation_key", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("total_score", sa.String(length=32), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("course_id", "generation_key", name="uq_exam_generation_key"),
    )
    op.create_index("ix_exams_course_id", "exams", ["course_id"])
    op.create_index("ix_exams_user_id", "exams", ["user_id"])
    op.create_index("ix_exams_blueprint_version_id", "exams", ["blueprint_version_id"])
    op.create_index("ix_exams_focus_version_id", "exams", ["focus_version_id"])
    op.create_index("ix_exams_status", "exams", ["status"])

    op.create_table(
        "questions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "exam_id",
            sa.String(length=36),
            sa.ForeignKey("exams.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("type_name", sa.String(length=80), nullable=False),
        sa.Column("control", sa.String(length=48), nullable=False),
        sa.Column("scoring_mode", sa.String(length=24), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("points", sa.String(length=32), nullable=False),
        sa.Column("difficulty", sa.String(length=24), nullable=False),
        sa.Column("answer", sa.JSON(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("focus_id", sa.String(length=36), nullable=False),
        sa.Column("rubric", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("exam_id", "number", name="uq_exam_question_number"),
    )
    op.create_index("ix_questions_exam_id", "questions", ["exam_id"])
    op.create_index("ix_questions_focus_id", "questions", ["focus_id"])
    op.create_index("ix_questions_fingerprint", "questions", ["fingerprint"])

    op.create_table(
        "exam_build_jobs",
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
            sa.ForeignKey("blueprint_versions.id"),
            nullable=False,
        ),
        sa.Column(
            "focus_version_id",
            sa.String(length=36),
            sa.ForeignKey("focus_versions.id"),
            nullable=False,
        ),
        sa.Column("generation_key", sa.String(length=160), nullable=False),
        sa.Column("material_version_ids", sa.JSON(), nullable=False),
        sa.Column("blueprint_snapshot", sa.JSON(), nullable=False),
        sa.Column("focus_snapshot", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("completed_questions", sa.Integer(), nullable=False),
        sa.Column("total_questions", sa.Integer(), nullable=False),
        sa.Column("retry_counts", sa.JSON(), nullable=False),
        sa.Column("progress", sa.JSON(), nullable=False),
        sa.Column("gaps", sa.JSON(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "exam_id",
            sa.String(length=36),
            sa.ForeignKey("exams.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.Column("locked_by", sa.String(length=160), nullable=True),
        sa.Column("lock_expires_at", sa.Integer(), nullable=True),
        sa.UniqueConstraint("course_id", "generation_key", name="uq_exam_job_generation_key"),
    )
    op.create_index("ix_exam_build_jobs_course_id", "exam_build_jobs", ["course_id"])
    op.create_index("ix_exam_build_jobs_user_id", "exam_build_jobs", ["user_id"])
    op.create_index(
        "ix_exam_build_jobs_blueprint_version_id", "exam_build_jobs", ["blueprint_version_id"]
    )
    op.create_index(
        "ix_exam_build_jobs_focus_version_id", "exam_build_jobs", ["focus_version_id"]
    )
    op.create_index("ix_exam_build_jobs_status", "exam_build_jobs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_exam_build_jobs_status", table_name="exam_build_jobs")
    op.drop_index("ix_exam_build_jobs_focus_version_id", table_name="exam_build_jobs")
    op.drop_index("ix_exam_build_jobs_blueprint_version_id", table_name="exam_build_jobs")
    op.drop_index("ix_exam_build_jobs_user_id", table_name="exam_build_jobs")
    op.drop_index("ix_exam_build_jobs_course_id", table_name="exam_build_jobs")
    op.drop_table("exam_build_jobs")
    op.drop_index("ix_questions_fingerprint", table_name="questions")
    op.drop_index("ix_questions_focus_id", table_name="questions")
    op.drop_index("ix_questions_exam_id", table_name="questions")
    op.drop_table("questions")
    op.drop_index("ix_exams_status", table_name="exams")
    op.drop_index("ix_exams_focus_version_id", table_name="exams")
    op.drop_index("ix_exams_blueprint_version_id", table_name="exams")
    op.drop_index("ix_exams_user_id", table_name="exams")
    op.drop_index("ix_exams_course_id", table_name="exams")
    op.drop_table("exams")
