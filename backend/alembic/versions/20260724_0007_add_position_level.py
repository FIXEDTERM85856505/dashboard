"""增加岗位级别字段。

Revision ID: 20260724_0007
Revises: 20260717_0006
Create Date: 2026-07-24
"""

from alembic import op
import sqlalchemy as sa


revision = "20260724_0007"
down_revision = "20260717_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("position", sa.Column("position_level", sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column("position", "position_level")
