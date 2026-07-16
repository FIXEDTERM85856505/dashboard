"""创建 SSO 用户、角色与岗位授权映射。

Revision ID: 20260715_0005
Revises: 20260715_0004
Create Date: 2026-07-15
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20260715_0005"
down_revision = "20260715_0004"
branch_labels = None
depends_on = None


user_role = postgresql.ENUM(
    "VIEWER",
    "CALIBRATION_EDITOR",
    "HR_ADMIN",
    "SYSTEM_ADMIN",
    name="user_role",
    create_type=False,
)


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
    user_role.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "app_user",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *timestamp_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_app_user"),
        sa.UniqueConstraint("subject", name="uq_app_user_subject"),
    )
    op.create_table(
        "app_user_role",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", user_role, nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name="fk_app_user_role_user_id_app_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "role", name="pk_app_user_role"),
    )
    op.create_table(
        "user_position_access",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("position_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["position_id"], ["position.id"], name="fk_user_position_access_position_id_position", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name="fk_user_position_access_user_id_app_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "position_id", name="pk_user_position_access"),
    )
    op.create_index(
        "ix_user_position_access_position_id",
        "user_position_access",
        ["position_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_position_access_position_id", table_name="user_position_access")
    op.drop_table("user_position_access")
    op.drop_table("app_user_role")
    op.drop_table("app_user")
    user_role.drop(op.get_bind(), checkfirst=True)
