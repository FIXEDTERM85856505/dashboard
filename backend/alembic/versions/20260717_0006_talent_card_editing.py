"""增加可编辑 Talent Card 的资料与并发版本字段。

Revision ID: 20260717_0006
Revises: 20260715_0005
Create Date: 2026-07-17
"""

from alembic import op
import sqlalchemy as sa


revision = "20260717_0006"
down_revision = "20260715_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "talent",
        sa.Column("key_to_retain", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "talent",
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
    )
    op.add_column(
        "position",
        sa.Column("span_of_control", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("position", "span_of_control")
    op.drop_column("talent", "version")
    op.drop_column("talent", "key_to_retain")
