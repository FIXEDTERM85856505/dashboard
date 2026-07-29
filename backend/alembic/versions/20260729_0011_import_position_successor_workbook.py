"""支持 Position Pool、Successor Pool 与 SPL Overview 数据。

Revision ID: 20260729_0011
Revises: 20260729_0010
Create Date: 2026-07-29
"""

from alembic import op
import sqlalchemy as sa


revision = "20260729_0011"
down_revision = "20260729_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("talent", sa.Column("successor_no", sa.String(length=20), nullable=True))
    op.add_column("talent", sa.Column("org_unit", sa.String(length=160), nullable=True))
    op.add_column("talent", sa.Column("performance_check", sa.Boolean(), nullable=True))
    op.add_column("talent", sa.Column("tenure_check", sa.Boolean(), nullable=True))
    op.add_column("talent", sa.Column("retirement_check", sa.Boolean(), nullable=True))
    op.add_column("talent", sa.Column("career_element_check", sa.Boolean(), nullable=True))
    op.add_column("talent", sa.Column("working_history", sa.Text(), nullable=True))
    op.add_column("nomination", sa.Column("position_mapping", sa.Text(), nullable=True))
    op.add_column("nomination", sa.Column("movement_year", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("nomination", "movement_year")
    op.drop_column("nomination", "position_mapping")
    op.drop_column("talent", "working_history")
    op.drop_column("talent", "career_element_check")
    op.drop_column("talent", "retirement_check")
    op.drop_column("talent", "tenure_check")
    op.drop_column("talent", "performance_check")
    op.drop_column("talent", "org_unit")
    op.drop_column("talent", "successor_no")
