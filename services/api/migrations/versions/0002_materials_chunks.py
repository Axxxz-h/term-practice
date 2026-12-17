"""Add uploaded materials, parse jobs and source chunks."""

import sqlalchemy as sa
from alembic import op

revision = "0002_materials_chunks"
down_revision = "0001_users_courses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "materials",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.String(length=36), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("normalized_name", sa.String(length=255), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("content_type", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("object_key", sa.String(length=768), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("total_units", sa.Integer(), nullable=False),
        sa.Column("parsed_units", sa.Integer(), nullable=False),
        sa.Column("needs_confirmation_units", sa.Integer(), nullable=False),
        sa.Column("failed_units", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("course_id", "normalized_name", "version", name="uq_material_version"),
        sa.UniqueConstraint("object_key", name="uq_material_object_key"),
    )
    op.create_index("ix_materials_user_id", "materials", ["user_id"])
    op.create_index("ix_materials_course_id", "materials", ["course_id"])
    op.create_index("ix_materials_is_current", "materials", ["is_current"])
    op.create_index("ix_materials_status", "materials", ["status"])

    op.create_table(
        "material_parse_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "material_id",
            sa.String(length=36),
            sa.ForeignKey("materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.Column("canceled_at", sa.Integer(), nullable=True),
        sa.UniqueConstraint("material_id", name="uq_material_parse_job_material"),
    )
    op.create_index("ix_material_parse_jobs_material_id", "material_parse_jobs", ["material_id"])
    op.create_index("ix_material_parse_jobs_status", "material_parse_jobs", ["status"])

    op.create_table(
        "source_chunks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "material_id",
            sa.String(length=36),
            sa.ForeignKey("materials.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("unit_key", sa.String(length=128), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("location", sa.JSON(), nullable=False),
        sa.Column("error_codes", sa.JSON(), nullable=False),
        sa.Column("user_transcription", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.UniqueConstraint("material_id", "unit_key", "chunk_index", name="uq_source_chunk_unit"),
    )
    op.create_index("ix_source_chunks_material_id", "source_chunks", ["material_id"])
    op.create_index("ix_source_chunks_status", "source_chunks", ["status"])
    op.create_index("ix_source_chunks_material_unit", "source_chunks", ["material_id", "unit_key"])


def downgrade() -> None:
    op.drop_index("ix_source_chunks_material_unit", table_name="source_chunks")
    op.drop_index("ix_source_chunks_status", table_name="source_chunks")
    op.drop_index("ix_source_chunks_material_id", table_name="source_chunks")
    op.drop_table("source_chunks")
    op.drop_index("ix_material_parse_jobs_status", table_name="material_parse_jobs")
    op.drop_index("ix_material_parse_jobs_material_id", table_name="material_parse_jobs")
    op.drop_table("material_parse_jobs")
    op.drop_index("ix_materials_status", table_name="materials")
    op.drop_index("ix_materials_is_current", table_name="materials")
    op.drop_index("ix_materials_course_id", table_name="materials")
    op.drop_index("ix_materials_user_id", table_name="materials")
    op.drop_table("materials")
