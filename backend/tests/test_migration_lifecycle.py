from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent

from app.db.session import engine


def test_core_migration_can_downgrade_and_upgrade_again() -> None:
    config = Config("alembic.ini")

    command.downgrade(config, "20260715_0001")
    tables_after_downgrade = set(inspect(engine).get_table_names())
    assert {
        "position",
        "talent",
        "nomination",
        "talent_assessment",
        "calibration_result",
        "calibration_readiness_tracking",
        "import_batch",
        "import_row_source",
        "export_event",
        "audit_log",
        "app_user",
        "app_user_role",
        "user_position_access",
    }.isdisjoint(tables_after_downgrade)

    command.upgrade(config, "head")
    tables_after_upgrade = set(inspect(engine).get_table_names())
    assert {
        "position",
        "talent",
        "nomination",
        "talent_assessment",
        "calibration_result",
        "calibration_readiness_tracking",
        "import_batch",
        "import_row_source",
        "export_event",
        "audit_log",
        "app_user",
        "app_user_role",
        "user_position_access",
    }.issubset(tables_after_upgrade)
    talent_columns = {item["name"] for item in inspect(engine).get_columns("talent")}
    position_columns = {item["name"] for item in inspect(engine).get_columns("position")}
    assert {
        "version",
        "key_to_retain",
        "successor_no",
        "org_unit",
        "performance_check",
        "tenure_check",
        "retirement_check",
        "career_element_check",
        "working_history",
        "position_nomination",
        "readiness_recommendation",
    }.issubset(talent_columns)
    nomination_columns = {item["name"] for item in inspect(engine).get_columns("nomination")}
    assert {"cross_function", "position_mapping", "movement_year"}.issubset(
        nomination_columns
    )
    assert {"span_of_control", "position_level"}.issubset(position_columns)
    tracking_columns = {
        item["name"]
        for item in inspect(engine).get_columns("calibration_readiness_tracking")
    }
    assert {
        "calibration_result_id",
        "readiness",
        "nomination_id",
        "next_step_development",
        "cross_gb",
        "cross_function",
        "position_mapping_id",
        "position_mapping",
        "movement_year",
        "follow_up_action",
        "responsible",
        "tracking_time",
    }.issubset(tracking_columns)


def test_audit_migration_downgrades_after_soft_delete_replacement() -> None:
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    with Session(engine) as session:
        talent = Talent(employee_ref="MIGRATION-TALENT-001", display_name="虚构迁移人才")
        position = Position(position_code="MIGRATION/POSITION-001", division="TEST")
        session.add_all([talent, position])
        session.flush()
        session.add_all(
            [
                Nomination(
                    position_id=position.id,
                    talent_id=talent.id,
                    readiness=ReadinessLevel.READY_NOW,
                    source_type=NominationSource.DROPDOWN,
                    created_by="migration-test",
                    updated_by="migration-test",
                    is_deleted=True,
                ),
                Nomination(
                    position_id=position.id,
                    talent_id=talent.id,
                    readiness=ReadinessLevel.READY_NOW,
                    source_type=NominationSource.DROPDOWN,
                    created_by="migration-test",
                    updated_by="migration-test",
                ),
            ]
        )
        session.commit()

    try:
        command.downgrade(config, "20260715_0003")
        columns = {item["name"] for item in inspect(engine).get_columns("nomination")}
        assert "is_deleted" not in columns
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM nomination")) == 1
    finally:
        command.upgrade(config, "head")
