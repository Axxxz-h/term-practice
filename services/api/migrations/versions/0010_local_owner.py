"""Consolidate existing data under the single built-in local owner and drop account rows."""

import time

import sqlalchemy as sa
from alembic import op

revision = "0010_local_owner"
down_revision = "0009_model_processing_consent"
branch_labels = None
depends_on = None

LOCAL_USER_ID = "00000000-0000-0000-0000-000000000001"
LOCAL_USER_EMAIL = "local@term-practice.local"
OWNED_TABLES = (
    "courses",
    "materials",
    "blueprint_versions",
    "focus_versions",
    "exams",
    "exam_build_jobs",
    "attempts",
    "question_reports",
    "deletion_tombstones",
)


def upgrade() -> None:
    bind = op.get_bind()
    exists = bind.execute(
        sa.text("SELECT id FROM users WHERE id = :id"), {"id": LOCAL_USER_ID}
    ).first()
    if exists is None:
        now = int(time.time())
        bind.execute(
            sa.text(
                "INSERT INTO users (id, email, password_hash, is_verified, created_at, verified_at) "
                "VALUES (:id, :email, :password_hash, :is_verified, :created_at, :verified_at)"
            ),
            {
                "id": LOCAL_USER_ID,
                "email": LOCAL_USER_EMAIL,
                "password_hash": "!local-user-without-password",
                "is_verified": True,
                "created_at": now,
                "verified_at": now,
            },
        )
    for table in OWNED_TABLES:
        bind.execute(
            sa.text(f"UPDATE {table} SET user_id = :local WHERE user_id != :local"),
            {"local": LOCAL_USER_ID},
        )
    bind.execute(sa.text("DELETE FROM user_sessions"))
    bind.execute(sa.text("DELETE FROM auth_tokens"))
    bind.execute(sa.text("DELETE FROM users WHERE id != :local"), {"local": LOCAL_USER_ID})


def downgrade() -> None:
    # Data consolidation is intentionally not reversible; the schema is unchanged.
    pass