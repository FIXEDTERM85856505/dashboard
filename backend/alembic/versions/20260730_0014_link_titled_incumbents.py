"""补齐同名 Successor Pool 人才导致缺失的 Incumbent 关联。

Revision ID: 20260730_0014
Revises: 20260729_0013
Create Date: 2026-07-30
"""

from alembic import op


revision = "20260730_0014"
down_revision = "20260729_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        r"""
        WITH normalized_talents AS (
            SELECT
                id,
                regexp_replace(
                    regexp_replace(lower(btrim(display_name)), '\s+', ' ', 'g'),
                    '^(mr|mrs|ms|miss|dr)\.?\s+',
                    ''
                ) AS name_key
            FROM talent
            WHERE is_active IS TRUE
              AND successor_no IS NULL
        ),
        unique_incumbents AS (
            SELECT name_key, (array_agg(id))[1] AS talent_id
            FROM normalized_talents
            GROUP BY name_key
            HAVING count(*) = 1
        )
        UPDATE position AS position_row
        SET incumbent_talent_id = unique_incumbents.talent_id
        FROM unique_incumbents
        WHERE position_row.incumbent_talent_id IS NULL
          AND position_row.incumbent_name_snapshot ~* '^(mr|ms)\.?\s+'
          AND regexp_replace(
                regexp_replace(
                    lower(btrim(position_row.incumbent_name_snapshot)),
                    '\s+',
                    ' ',
                    'g'
                ),
                '^(mr|mrs|ms|miss|dr)\.?\s+',
                ''
              ) = unique_incumbents.name_key
        """
    )


def downgrade() -> None:
    # 数据关联无法在不误删既有关系的情况下安全回退。
    pass
