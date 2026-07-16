from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.domain_errors import DomainConflict
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.models.talent_assessment import TalentAssessment
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.nominations import NominationCreate
from app.services.nomination_service import NominationService
from app.services.rule_service import RuleService


def seed_rule_position(
    session_factory: sessionmaker[Session],
) -> tuple[UUID, UUID, UUID]:
    with UnitOfWork(session_factory) as unit_of_work:
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")
        first = unit_of_work.talents.add(Talent(display_name="规则人才甲"))
        second = unit_of_work.talents.add(Talent(display_name="规则人才乙"))
        position = unit_of_work.positions.add(
            Position(position_code="RULE/POSITION-001", division="RULE")
        )
        unit_of_work.session.flush()
        return position.id, first.id, second.id


def test_position_rules_cover_missing_and_meeting_states(
    session_factory: sessionmaker[Session],
) -> None:
    position_id, first_id, second_id = seed_rule_position(session_factory)
    with session_factory() as session:
        initial = {rule.code: rule.status for rule in RuleService(session).position_rules(position_id)}
    assert initial["RULE-01"] == "NOT_MEET"
    assert initial["RULE-02"] == "NOT_MEET"
    assert initial["RULE-03"] == "NOT_MEET"

    with UnitOfWork(session_factory) as unit_of_work:
        unit_of_work.nominations.add(
            Nomination(
                position_id=position_id, talent_id=first_id,
                readiness=ReadinessLevel.READY_NOW, source_type=NominationSource.DROPDOWN,
                cross_gb=True, created_by="test", updated_by="test",
            )
        )
        unit_of_work.nominations.add(
            Nomination(
                position_id=position_id, talent_id=second_id,
                readiness=ReadinessLevel.READY_2_3_YEARS, source_type=NominationSource.DROPDOWN,
                created_by="test", updated_by="test",
            )
        )
    with session_factory() as session:
        complete = RuleService(session).position_rules(position_id)
    assert all(rule.status == "MEET" for rule in complete)


def test_risk_and_manual_reason_rules_are_live(
    session_factory: sessionmaker[Session],
) -> None:
    position_id, _, _ = seed_rule_position(session_factory)
    with UnitOfWork(session_factory) as unit_of_work:
        position = unit_of_work.positions.get(position_id)
        assert position is not None
        position.vacancy_risk = True
        unit_of_work.nominations.add(
            Nomination(
                position_id=position_id, readiness=ReadinessLevel.READY_NOW,
                source_type=NominationSource.MANUAL, manual_input="手工人才",
                created_by="test", updated_by="test",
            )
        )
    with session_factory() as session:
        failed = {rule.code for rule in RuleService(session).active_reminders(position_id)}
    assert {"RULE-06", "RULE-07"}.issubset(failed)

    with UnitOfWork(session_factory) as unit_of_work:
        position = unit_of_work.positions.get(position_id)
        assert position is not None
        position.vacancy_triggers = "示例触发原因"
        manual = unit_of_work.nominations.list_for_position(position_id)[0]
        manual.nomination_note = "示例手工提名原因"
    with session_factory() as session:
        failed = {rule.code for rule in RuleService(session).active_reminders(position_id)}
    assert "RULE-06" not in failed
    assert "RULE-07" not in failed


def test_talent_checks_return_stable_statuses(
    session_factory: sessionmaker[Session],
) -> None:
    position_id, first_id, _ = seed_rule_position(session_factory)
    with UnitOfWork(session_factory) as unit_of_work:
        talent = unit_of_work.talents.get(first_id)
        assert talent is not None
        talent.performance = "Strong"
        talent.tenure_count = "1 year"
        talent.retirement_countdown = "2 years"
        talent.tp_info = "TP2"
        talent.tp_year = 2026
        unit_of_work.session.add(
            TalentAssessment(talent_id=first_id, cross_division=True)
        )
        unit_of_work.nominations.add(
            Nomination(
                position_id=position_id, talent_id=first_id,
                readiness=ReadinessLevel.READY_NOW, source_type=NominationSource.DROPDOWN,
                created_by="test", updated_by="test",
            )
        )
    with session_factory() as session:
        talent = session.get(Talent, first_id)
        assessment = session.get(TalentAssessment, first_id)
        nominations = list(session.scalars(select(Nomination)).all())
        checks = {item.code: item.status for item in RuleService(session).talent_checks(talent, nominations, assessment)}
    assert checks == {
        "PERFORMANCE": "MEET", "TENURE": "WARNING", "RETIREMENT": "WARNING",
        "TP_INFO": "MEET", "CAREER_ELEMENT": "MEET", "READINESS_POOL": "MEET",
    }


def test_concurrent_third_position_nomination_allows_only_one_request(
    session_factory: sessionmaker[Session],
) -> None:
    with UnitOfWork(session_factory) as unit_of_work:
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")
        talent = unit_of_work.talents.add(Talent(display_name="并发规则人才"))
        positions = [
            unit_of_work.positions.add(
                Position(position_code=f"RULE/CONCURRENT-{index}", division="RULE")
            )
            for index in range(1, 4)
        ]
        unit_of_work.session.flush()
        unit_of_work.nominations.add(
            Nomination(
                position_id=positions[0].id,
                talent_id=talent.id,
                readiness=ReadinessLevel.READY_NOW,
                source_type=NominationSource.DROPDOWN,
                created_by="test",
                updated_by="test",
            )
        )
        talent_id = talent.id
        candidate_position_ids = [positions[1].id, positions[2].id]

    start = Barrier(2)

    def create_nomination(position_id: UUID) -> str:
        with session_factory() as session:
            start.wait(timeout=5)
            try:
                NominationService(session).create(
                    position_id,
                    NominationCreate(
                        talent_id=talent_id,
                        readiness=ReadinessLevel.READY_2_3_YEARS,
                        source_type=NominationSource.DROPDOWN,
                    ),
                    actor="concurrency-test",
                    request_id=f"concurrency-{position_id}",
                )
            except DomainConflict as error:
                session.rollback()
                return error.code
            return "CREATED"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(create_nomination, candidate_position_ids))

    assert sorted(results) == ["CREATED", "TALENT_POSITION_LIMIT"]
    with session_factory() as session:
        associated_position_count = session.scalar(
            select(func.count(func.distinct(Nomination.position_id))).where(
                Nomination.talent_id == talent_id
            )
        )
    assert associated_position_count == 2
