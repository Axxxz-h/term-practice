"""Persist scores, review items, and question reports."""

import sqlalchemy as sa
from alembic import op

revision = "0007_review_reports"
down_revision = "0006_attempts_answers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "attempt_scores",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "attempt_id",
            sa.String(length=36),
            sa.ForeignKey("attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            sa.String(length=36),
            sa.ForeignKey("questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("points_awarded", sa.String(length=32), nullable=False),
        sa.Column("max_points", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=False),
        sa.Column("source_evidence_ids", sa.JSON(), nullable=False),
        sa.Column("excluded", sa.Boolean(), nullable=False),
        sa.Column("self_checks", sa.JSON(), nullable=True),
        sa.Column("self_awarded_points", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("attempt_id", "question_id", name="uq_attempt_score_question"),
    )
    op.create_index("ix_attempt_scores_attempt_id", "attempt_scores", ["attempt_id"])
    op.create_index("ix_attempt_scores_question_id", "attempt_scores", ["question_id"])
    op.create_table(
        "review_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "attempt_id",
            sa.String(length=36),
            sa.ForeignKey("attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            sa.String(length=36),
            sa.ForeignKey("questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("focus_point_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("review_reason", sa.String(length=48), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "attempt_id", "question_id", "review_reason", name="uq_review_item_reason"
        ),
    )
    op.create_index("ix_review_items_attempt_id", "review_items", ["attempt_id"])
    op.create_index("ix_review_items_question_id", "review_items", ["question_id"])
    op.create_index("ix_review_items_focus_point_id", "review_items", ["focus_point_id"])
    op.create_index("ix_review_items_status", "review_items", ["status"])
    op.create_table(
        "question_reports",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "question_id",
            sa.String(length=36),
            sa.ForeignKey("questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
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
            "attempt_id",
            sa.String(length=36),
            sa.ForeignKey("attempts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("question_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("exclude_from_attempt_score", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
    )
    for name, column in (
        ("question_id", "question_id"),
        ("course_id", "course_id"),
        ("user_id", "user_id"),
        ("question_fingerprint", "question_fingerprint"),
        ("status", "status"),
    ):
        op.create_index(f"ix_question_reports_{name}", "question_reports", [column])


def downgrade() -> None:
    for name in ("status", "question_fingerprint", "user_id", "course_id", "question_id"):
        op.drop_index(f"ix_question_reports_{name}", table_name="question_reports")
    op.drop_table("question_reports")
    op.drop_index("ix_review_items_status", table_name="review_items")
    op.drop_index("ix_review_items_focus_point_id", table_name="review_items")
    op.drop_index("ix_review_items_question_id", table_name="review_items")
    op.drop_index("ix_review_items_attempt_id", table_name="review_items")
    op.drop_table("review_items")
    op.drop_index("ix_attempt_scores_question_id", table_name="attempt_scores")
    op.drop_index("ix_attempt_scores_attempt_id", table_name="attempt_scores")
    op.drop_table("attempt_scores")
