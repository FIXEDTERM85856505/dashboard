from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.commands.seed_development import seed
from app.core.domain_errors import DomainConflict
from app.models.calibration_result import CalibrationResult
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.domain import TalentRead
from app.services.talent_service import TalentService


def add_context(unit_of_work: UnitOfWork, suffix: str = "001") -> tuple[Talent, Position]:
    if unit_of_work.session is None:
        raise RuntimeError("UnitOfWork 未初始化。")

    talent = unit_of_work.talents.add(
        Talent(
            employee_ref=f"TEST-TALENT-{suffix}",
            display_name=f"测试人才{suffix}",
        )
    )
    position = unit_of_work.positions.add(
        Position(
            position_code=f"TEST/POSITION-{suffix}",
            position_name=f"测试岗位{suffix}",
            division="TEST",
        )
    )
    unit_of_work.session.flush()
    return talent, position


def test_position_unique_constraint_maps_to_stable_error(
    session_factory: sessionmaker[Session],
) -> None:
    with pytest.raises(DomainConflict) as captured:
        with UnitOfWork(session_factory) as unit_of_work:
            unit_of_work.positions.add(
                Position(position_code="TEST/DUPLICATE", division="TEST")
            )
            unit_of_work.positions.add(
                Position(position_code="TEST/DUPLICATE", division="TEST")
            )

    assert captured.value.code == "POSITION_CODE_EXISTS"
    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(Position))
    assert count == 0


def test_nomination_source_constraint_rejects_blank_manual_input(
    session_factory: sessionmaker[Session],
) -> None:
    with UnitOfWork(session_factory) as unit_of_work:
        _, position = add_context(unit_of_work)
        position_id = position.id

    with pytest.raises(DomainConflict) as captured:
        with UnitOfWork(session_factory) as unit_of_work:
            unit_of_work.nominations.add(
                Nomination(
                    position_id=position_id,
                    readiness=ReadinessLevel.READY_NOW,
                    source_type=NominationSource.MANUAL,
                    manual_input="   ",
                    created_by="test-user",
                    updated_by="test-user",
                )
            )

    assert captured.value.code == "NOMINATION_SOURCE_INVALID"


def test_duplicate_nomination_maps_to_stable_error(
    session_factory: sessionmaker[Session],
) -> None:
    with UnitOfWork(session_factory) as unit_of_work:
        talent, position = add_context(unit_of_work)
        talent_id = talent.id
        position_id = position.id

    with pytest.raises(DomainConflict) as captured:
        with UnitOfWork(session_factory) as unit_of_work:
            for _ in range(2):
                unit_of_work.nominations.add(
                    Nomination(
                        position_id=position_id,
                        talent_id=talent_id,
                        readiness=ReadinessLevel.READY_NOW,
                        source_type=NominationSource.DROPDOWN,
                        created_by="test-user",
                        updated_by="test-user",
                    )
                )

    assert captured.value.code == "NOMINATION_DUPLICATE"


def test_calibration_context_is_unique_but_different_positions_are_isolated(
    session_factory: sessionmaker[Session],
) -> None:
    with UnitOfWork(session_factory) as unit_of_work:
        talent, first_position = add_context(unit_of_work)
        second_position = unit_of_work.positions.add(
            Position(position_code="TEST/POSITION-002", division="TEST")
        )
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")
        unit_of_work.session.flush()
        talent_id = talent.id
        first_position_id = first_position.id
        second_position_id = second_position.id

        unit_of_work.calibration_results.add(
            CalibrationResult(
                position_id=first_position_id,
                talent_id=talent_id,
                calibration_year=2027,
            )
        )
        unit_of_work.calibration_results.add(
            CalibrationResult(
                position_id=second_position_id,
                talent_id=talent_id,
                calibration_year=2027,
            )
        )

    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(CalibrationResult))
    assert count == 2

    with pytest.raises(DomainConflict) as captured:
        with UnitOfWork(session_factory) as unit_of_work:
            unit_of_work.calibration_results.add(
                CalibrationResult(
                    position_id=first_position_id,
                    talent_id=talent_id,
                    calibration_year=2027,
                )
            )

    assert captured.value.code == "CALIBRATION_RESULT_DUPLICATE"


def test_exception_rolls_back_entire_transaction(
    session_factory: sessionmaker[Session],
) -> None:
    with pytest.raises(RuntimeError, match="测试事务失败"):
        with UnitOfWork(session_factory) as unit_of_work:
            unit_of_work.talents.add(
                Talent(employee_ref="TEST-ROLLBACK", display_name="回滚测试人才")
            )
            raise RuntimeError("测试事务失败")

    with session_factory() as session:
        result = session.scalar(
            select(Talent).where(Talent.employee_ref == "TEST-ROLLBACK")
        )
    assert result is None


def test_talent_service_prevents_deleting_associated_talent(
    session_factory: sessionmaker[Session],
) -> None:
    with UnitOfWork(session_factory) as unit_of_work:
        talent, position = add_context(unit_of_work)
        position.incumbent_talent_id = talent.id
        talent_id = talent.id

    service = TalentService(lambda: UnitOfWork(session_factory))
    with pytest.raises(DomainConflict) as captured:
        service.delete(talent_id)

    assert captured.value.code == "TALENT_IN_USE"
    with session_factory() as session:
        assert session.get(Talent, talent_id) is not None


def test_talent_service_deletes_unassociated_talent(
    session_factory: sessionmaker[Session],
) -> None:
    talent_id = uuid4()
    with UnitOfWork(session_factory) as unit_of_work:
        unit_of_work.talents.add(
            Talent(id=talent_id, employee_ref="TEST-DELETE", display_name="删除测试人才")
        )

    TalentService(lambda: UnitOfWork(session_factory)).delete(talent_id)

    with session_factory() as session:
        assert session.get(Talent, talent_id) is None


def test_development_seed_is_idempotent(
    session_factory: sessionmaker[Session],
) -> None:
    del session_factory
    seed()
    seed()

    with UnitOfWork() as unit_of_work:
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")
        talent_count = unit_of_work.session.scalar(
            select(func.count()).select_from(Talent).where(Talent.employee_ref.like("DEV-%"))
        )
        position_count = unit_of_work.session.scalar(
            select(func.count())
            .select_from(Position)
            .where(Position.position_code.like("DEV/%"))
        )
        nomination_count = unit_of_work.session.scalar(
            select(func.count()).select_from(Nomination)
        )

    assert (talent_count, position_count, nomination_count) == (2, 1, 1)


def test_talent_response_schema_does_not_expose_employee_ref() -> None:
    assert "employee_ref" not in TalentRead.model_fields
