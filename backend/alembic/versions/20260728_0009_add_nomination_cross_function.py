"""为岗位提名增加 Cross-function 标记。

Revision ID: 20260728_0009
Revises: 20260727_0008
Create Date: 2026-07-28
"""

from alembic import op
import sqlalchemy as sa


revision = "20260728_0009"
down_revision = "20260727_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "nomination",
        sa.Column(
            "cross_function",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("nomination", "cross_function")
