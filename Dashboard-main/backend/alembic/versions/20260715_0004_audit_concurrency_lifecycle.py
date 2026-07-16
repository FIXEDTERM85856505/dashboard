"""创建审计、版本控制、软删除与校准生命周期约束。

Revision ID: 20260715_0004
Revises: 20260715_0003
Create Date: 2026-07-15
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20260715_0004"
down_revision = "20260715_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "nomination",
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "nomination",
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "nomination",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "nomination",
        sa.Column("deleted_by", sa.String(length=160), nullable=True),
    )
    op.drop_index("uq_nomination_position_talent_readiness", table_name="nomination")
    op.create_index(
        "uq_nomination_position_talent_readiness",
        "nomination",
        ["position_id", "talent_id", "readiness"],
        unique=True,
        postgresql_where=sa.text("talent_id IS NOT NULL AND is_deleted = false"),
    )

    op.add_column(
        "talent_assessment",
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.create_check_constraint(
        "ck_calibration_result_meeting_status",
        "calibration_result",
        "meeting_status IN ('DRAFT', 'SUBMITTED', 'REOPENED')",
    )

    op.create_table(
        "audit_log",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("actor", sa.String(length=160), nullable=False),
        sa.Column("request_id", sa.String(length=80), nullable=False),
        sa.Column("changes", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
    )
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])
    op.create_index("ix_audit_log_entity", "audit_log", ["entity_type", "entity_id"])
    op.create_index("ix_audit_log_actor", "audit_log", ["actor"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])
    op.execute(
        """
        CREATE FUNCTION prevent_audit_log_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log is immutable';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_log_immutable
        BEFORE UPDATE OR DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_log_immutable ON audit_log")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_mutation()")
    op.drop_index("ix_audit_log_action", table_name="audit_log")
    op.drop_index("ix_audit_log_actor", table_name="audit_log")
    op.drop_index("ix_audit_log_entity", table_name="audit_log")
    op.drop_index("ix_audit_log_created_at", table_name="audit_log")
    op.drop_table("audit_log")

    op.drop_constraint(
        "ck_calibration_result_meeting_status",
        "calibration_result",
        type_="check",
    )
    op.drop_column("talent_assessment", "version")
    # 旧版本没有软删除语义；保留有效替代提名并移除已删除历史，才能恢复旧唯一索引。
    op.execute("DELETE FROM nomination WHERE is_deleted = true")
    op.drop_index("uq_nomination_position_talent_readiness", table_name="nomination")
    op.create_index(
        "uq_nomination_position_talent_readiness",
        "nomination",
        ["position_id", "talent_id", "readiness"],
        unique=True,
        postgresql_where=sa.text("talent_id IS NOT NULL"),
    )
    op.drop_column("nomination", "deleted_by")
    op.drop_column("nomination", "deleted_at")
    op.drop_column("nomination", "is_deleted")
    op.drop_column("nomination", "version")
