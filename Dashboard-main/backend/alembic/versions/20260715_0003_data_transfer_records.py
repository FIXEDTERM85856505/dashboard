"""创建 Excel 导入批次、行级来源与导出事件。

Revision ID: 20260715_0003
Revises: 20260715_0002
Create Date: 2026-07-15
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20260715_0003"
down_revision = "20260715_0002"
branch_labels = None
depends_on = None


def timestamp_columns() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "import_batch",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("preview_payload", postgresql.JSONB(), nullable=False),
        sa.Column("result_summary", postgresql.JSONB(), nullable=True),
        sa.Column("created_by", sa.String(length=160), nullable=False),
        *timestamp_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_import_batch"),
    )
    op.create_index(
        "ix_import_batch_file_sha256",
        "import_batch",
        ["file_sha256"],
    )
    op.create_index(
        "uq_import_batch_token_hash",
        "import_batch",
        ["token_hash"],
        unique=True,
    )

    op.create_table(
        "import_row_source",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sheet_name", sa.String(length=80), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(length=30), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=20), nullable=False),
        *timestamp_columns(),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["import_batch.id"],
            name="fk_import_row_source_batch_id_import_batch",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_import_row_source"),
    )
    op.create_index(
        "ix_import_row_source_batch_id",
        "import_row_source",
        ["batch_id"],
    )

    op.create_table(
        "export_event",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("filter_params", postgresql.JSONB(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(length=160), nullable=False),
        *timestamp_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_export_event"),
    )


def downgrade() -> None:
    op.drop_table("export_event")
    op.drop_index("ix_import_row_source_batch_id", table_name="import_row_source")
    op.drop_table("import_row_source")
    op.drop_index("uq_import_batch_token_hash", table_name="import_batch")
    op.drop_index("ix_import_batch_file_sha256", table_name="import_batch")
    op.drop_table("import_batch")
