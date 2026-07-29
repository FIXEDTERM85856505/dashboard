"""按岗位提名保存成熟度跟踪字段，并支持自由文本岗位映射。

Revision ID: 20260729_0010
Revises: 20260728_0009
Create Date: 2026-07-29
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20260729_0010"
down_revision = "20260728_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "calibration_readiness_tracking",
        sa.Column("nomination_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "calibration_readiness_tracking",
        sa.Column("position_mapping", sa.Text(), nullable=True),
    )
    op.drop_constraint(
        "uq_calibration_tracking_result_readiness",
        "calibration_readiness_tracking",
        type_="unique",
    )
    op.create_foreign_key(
        op.f("fk_calibration_readiness_tracking_nomination_id_nomination"),
        "calibration_readiness_tracking",
        "nomination",
        ["nomination_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_calibration_tracking_result_nomination",
        "calibration_readiness_tracking",
        ["calibration_result_id", "nomination_id"],
    )
    op.create_index(
        op.f("ix_calibration_readiness_tracking_nomination_id"),
        "calibration_readiness_tracking",
        ["nomination_id"],
        unique=False,
    )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM calibration_readiness_tracking AS duplicate
        USING calibration_readiness_tracking AS keeper
        WHERE duplicate.calibration_result_id = keeper.calibration_result_id
          AND duplicate.readiness = keeper.readiness
          AND duplicate.id::text > keeper.id::text
        """
    )
    op.drop_index(
        op.f("ix_calibration_readiness_tracking_nomination_id"),
        table_name="calibration_readiness_tracking",
    )
    op.drop_constraint(
        "uq_calibration_tracking_result_nomination",
        "calibration_readiness_tracking",
        type_="unique",
    )
    op.drop_constraint(
        op.f("fk_calibration_readiness_tracking_nomination_id_nomination"),
        "calibration_readiness_tracking",
        type_="foreignkey",
    )
    op.drop_column("calibration_readiness_tracking", "position_mapping")
    op.drop_column("calibration_readiness_tracking", "nomination_id")
    op.create_unique_constraint(
        "uq_calibration_tracking_result_readiness",
        "calibration_readiness_tracking",
        ["calibration_result_id", "readiness"],
    )
