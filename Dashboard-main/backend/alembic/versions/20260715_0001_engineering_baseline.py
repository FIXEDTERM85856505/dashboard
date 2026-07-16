"""建立不包含领域表的工程基线。

Revision ID: 20260715_0001
Revises:
Create Date: 2026-07-15
"""

revision = "20260715_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """领域表由 P1-02 的后续迁移创建。"""


def downgrade() -> None:
    """基线迁移不包含可移除对象。"""
