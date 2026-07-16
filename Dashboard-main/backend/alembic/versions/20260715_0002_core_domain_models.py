"""创建核心领域模型。

Revision ID: 20260715_0002
Revises: 20260715_0001
Create Date: 2026-07-15
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20260715_0002"
down_revision = "20260715_0001"
branch_labels = None
depends_on = None

readiness_level = postgresql.ENUM(
    "READY_NOW",
    "READY_2_3_YEARS",
    "READY_3_PLUS_YEARS",
    name="readiness_level",
    create_type=False,
)
nomination_source = postgresql.ENUM(
    "DROPDOWN",
    "MANUAL",
    name="nomination_source",
    create_type=False,
)


def timestamp_columns() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')
    readiness_level.create(op.get_bind(), checkfirst=True)
    nomination_source.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "talent",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("employee_ref", sa.String(length=100), nullable=True),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("grade", sa.String(length=40), nullable=True),
        sa.Column("division", sa.String(length=50), nullable=True),
        sa.Column("function_name", sa.String(length=80), nullable=True),
        sa.Column("location", sa.String(length=80), nullable=True),
        sa.Column("performance", sa.String(length=20), nullable=True),
        sa.Column("tp_info", sa.String(length=50), nullable=True),
        sa.Column("tp_year", sa.Integer(), nullable=True),
        sa.Column("current_position_since", sa.Date(), nullable=True),
        sa.Column("retirement_countdown", sa.String(length=30), nullable=True),
        sa.Column("tenure_count", sa.String(length=30), nullable=True),
        sa.Column("is_unstable", sa.Boolean(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        *timestamp_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_talent"),
        sa.UniqueConstraint("employee_ref", name="uq_talent_employee_ref"),
    )

    op.create_table(
        "position",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("position_code", sa.String(length=120), nullable=False),
        sa.Column("position_name", sa.String(length=200), nullable=True),
        sa.Column("division", sa.String(length=50), nullable=False),
        sa.Column("function_name", sa.String(length=80), nullable=True),
        sa.Column("location", sa.String(length=80), nullable=True),
        sa.Column("incumbent_talent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("incumbent_name_snapshot", sa.String(length=160), nullable=True),
        sa.Column(
            "vacancy_risk",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("vacancy_triggers", sa.Text(), nullable=True),
        sa.Column("estimated_timeline", sa.String(length=100), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        *timestamp_columns(),
        sa.ForeignKeyConstraint(
            ["incumbent_talent_id"],
            ["talent.id"],
            name="fk_position_incumbent_talent_id_talent",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_position"),
        sa.UniqueConstraint("position_code", name="uq_position_position_code"),
    )
    op.create_index(
        "ix_position_incumbent_talent_id",
        "position",
        ["incumbent_talent_id"],
        unique=False,
    )

    op.create_table(
        "talent_assessment",
        sa.Column("talent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("competency_leadership", sa.Text(), nullable=True),
        sa.Column("potential_willingness", sa.Text(), nullable=True),
        sa.Column("mobility_check", sa.Text(), nullable=True),
        sa.Column("cross_division", sa.Boolean(), nullable=True),
        sa.Column("cross_function", sa.Boolean(), nullable=True),
        sa.Column("international_experience", sa.Boolean(), nullable=True),
        sa.Column("leadership_experience", sa.Boolean(), nullable=True),
        sa.Column("project_experience", sa.Boolean(), nullable=True),
        sa.Column("movement_notes", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=160), nullable=True),
        *timestamp_columns(),
        sa.ForeignKeyConstraint(
            ["talent_id"],
            ["talent.id"],
            name="fk_talent_assessment_talent_id_talent",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("talent_id", name="pk_talent_assessment"),
    )

    op.create_table(
        "nomination",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("position_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("talent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("readiness", readiness_level, nullable=False),
        sa.Column("source_type", nomination_source, nullable=False),
        sa.Column("manual_input", sa.Text(), nullable=True),
        sa.Column("nomination_note", sa.Text(), nullable=True),
        sa.Column(
            "cross_gb",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "sort_order",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=30),
            server_default=sa.text("'DRAFT'"),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=160), nullable=False),
        sa.Column("updated_by", sa.String(length=160), nullable=False),
        *timestamp_columns(),
        sa.CheckConstraint(
            "(source_type = 'DROPDOWN' AND talent_id IS NOT NULL AND manual_input IS NULL) "
            "OR (source_type = 'MANUAL' AND talent_id IS NULL "
            "AND manual_input IS NOT NULL AND btrim(manual_input) <> '')",
            name=op.f("ck_nomination_source_fields"),
        ),
        sa.ForeignKeyConstraint(
            ["position_id"],
            ["position.id"],
            name="fk_nomination_position_id_position",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["talent_id"],
            ["talent.id"],
            name="fk_nomination_talent_id_talent",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_nomination"),
    )
    op.create_index("ix_nomination_position_id", "nomination", ["position_id"])
    op.create_index("ix_nomination_talent_id", "nomination", ["talent_id"])
    op.create_index(
        "uq_nomination_position_talent_readiness",
        "nomination",
        ["position_id", "talent_id", "readiness"],
        unique=True,
        postgresql_where=sa.text("talent_id IS NOT NULL"),
    )

    op.create_table(
        "calibration_result",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("position_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("talent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("calibration_year", sa.Integer(), nullable=False),
        sa.Column("ready_now_result", sa.Text(), nullable=True),
        sa.Column("ready_2_3_result", sa.Text(), nullable=True),
        sa.Column("ready_3_5_result", sa.Text(), nullable=True),
        sa.Column("development_action", sa.Text(), nullable=True),
        sa.Column(
            "meeting_status",
            sa.String(length=30),
            server_default=sa.text("'DRAFT'"),
            nullable=False,
        ),
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.String(length=160), nullable=True),
        *timestamp_columns(),
        sa.CheckConstraint(
            "calibration_year BETWEEN 2000 AND 2100",
            name=op.f("ck_calibration_result_year_range"),
        ),
        sa.ForeignKeyConstraint(
            ["position_id"],
            ["position.id"],
            name="fk_calibration_result_position_id_position",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["talent_id"],
            ["talent.id"],
            name="fk_calibration_result_talent_id_talent",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_calibration_result"),
        sa.UniqueConstraint(
            "position_id",
            "talent_id",
            "calibration_year",
            name="uq_calibration_position_talent_year",
        ),
    )
    op.create_index(
        "ix_calibration_result_position_id",
        "calibration_result",
        ["position_id"],
    )
    op.create_index(
        "ix_calibration_result_talent_id",
        "calibration_result",
        ["talent_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_calibration_result_talent_id",
        table_name="calibration_result",
    )
    op.drop_index(
        "ix_calibration_result_position_id",
        table_name="calibration_result",
    )
    op.drop_table("calibration_result")

    op.drop_index(
        "uq_nomination_position_talent_readiness",
        table_name="nomination",
    )
    op.drop_index("ix_nomination_talent_id", table_name="nomination")
    op.drop_index("ix_nomination_position_id", table_name="nomination")
    op.drop_table("nomination")
    op.drop_table("talent_assessment")

    op.drop_index("ix_position_incumbent_talent_id", table_name="position")
    op.drop_table("position")
    op.drop_table("talent")

    nomination_source.drop(op.get_bind(), checkfirst=True)
    readiness_level.drop(op.get_bind(), checkfirst=True)
