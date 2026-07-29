"""增加 Successor Pool 的 Age 字段。

Revision ID: 20260729_0013
Revises: 20260729_0012
Create Date: 2026-07-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20260729_0013"
down_revision = "20260729_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("talent", sa.Column("age", sa.String(length=30), nullable=True))


def downgrade() -> None:
    op.drop_column("talent", "age")
