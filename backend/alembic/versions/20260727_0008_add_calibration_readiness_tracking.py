"""增加按成熟度跟踪的校准明细表。

Revision ID: 20260727_0008
Revises: 20260724_0007
Create Date: 2026-07-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20260727_0008"
down_revision = "20260724_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    readiness_level = postgresql.ENUM(
        "READY_NOW",
        "READY_2_3_YEARS",
        "READY_3_PLUS_YEARS",
        name="readiness_level",
        create_type=False,
    )
    op.create_table(
        "calibration_readiness_tracking",
        sa.Column(
            "calibration_result_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("readiness", readiness_level, nullable=False),
        sa.Column("next_step_development", sa.Text(), nullable=True),
        sa.Column("cross_gb", sa.Boolean(), nullable=True),
        sa.Column("cross_function", sa.Boolean(), nullable=True),
        sa.Column("position_mapping_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("movement_year", sa.String(length=20), nullable=True),
        sa.Column("follow_up_action", sa.Text(), nullable=True),
        sa.Column("responsible", sa.String(length=160), nullable=True),
        sa.Column("tracking_time", sa.String(length=160), nullable=True),
        sa.Column("updated_by", sa.String(length=160), nullable=True),
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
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
        sa.CheckConstraint(
            "movement_year IS NULL OR movement_year IN "
            "('2026', '2027', '2028', '2029', '2030', '2030_ONWARD')",
            name=op.f("ck_calibration_readiness_tracking_movement_year"),
        ),
        sa.ForeignKeyConstraint(
            ["calibration_result_id"],
            ["calibration_result.id"],
            name=op.f(
                "fk_calibration_readiness_tracking_calibration_result_id_calibration_result"
            ),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["position_mapping_id"],
            ["position.id"],
            name=op.f(
                "fk_calibration_readiness_tracking_position_mapping_id_position"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "id", name=op.f("pk_calibration_readiness_tracking")
        ),
        sa.UniqueConstraint(
            "calibration_result_id",
            "readiness",
            name="uq_calibration_tracking_result_readiness",
        ),
    )
    op.create_index(
        op.f("ix_calibration_readiness_tracking_calibration_result_id"),
        "calibration_readiness_tracking",
        ["calibration_result_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_calibration_readiness_tracking_position_mapping_id"),
        "calibration_readiness_tracking",
        ["position_mapping_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_calibration_readiness_tracking_position_mapping_id"),
        table_name="calibration_readiness_tracking",
    )
    op.drop_index(
        op.f("ix_calibration_readiness_tracking_calibration_result_id"),
        table_name="calibration_readiness_tracking",
    )
    op.drop_table("calibration_readiness_tracking")
