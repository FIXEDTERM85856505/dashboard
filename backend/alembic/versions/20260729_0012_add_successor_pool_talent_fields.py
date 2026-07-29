"""增加 Successor Pool 人才卡字段。

Revision ID: 20260729_0012
Revises: 20260729_0011
Create Date: 2026-07-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20260729_0012"
down_revision = "20260729_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("talent", sa.Column("position_nomination", sa.Text(), nullable=True))
    op.add_column(
        "talent",
        sa.Column("readiness_recommendation", sa.String(length=30), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("talent", "readiness_recommendation")
    op.drop_column("talent", "position_nomination")
