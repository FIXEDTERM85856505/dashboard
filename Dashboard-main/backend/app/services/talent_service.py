from typing import Callable
from uuid import UUID

from sqlalchemy import select

from app.core.domain_errors import DomainConflict, DomainNotFound
from app.models.calibration_result import CalibrationResult
from app.models.nomination import Nomination
from app.models.position import Position
from app.repositories.unit_of_work import UnitOfWork


class TalentService:
    def __init__(self, unit_of_work_factory: Callable[[], UnitOfWork] = UnitOfWork) -> None:
        self.unit_of_work_factory = unit_of_work_factory

    def delete(self, talent_id: UUID) -> None:
        with self.unit_of_work_factory() as unit_of_work:
            if unit_of_work.session is None:
                raise RuntimeError("UnitOfWork 未初始化。")

            talent = unit_of_work.talents.get(talent_id)
            if talent is None:
                raise DomainNotFound("TALENT_NOT_FOUND", "人才不存在。")

            association_queries = (
                select(Position.id).where(Position.incumbent_talent_id == talent_id).limit(1),
                select(Nomination.id).where(Nomination.talent_id == talent_id).limit(1),
                select(CalibrationResult.id)
                .where(CalibrationResult.talent_id == talent_id)
                .limit(1),
            )
            if any(
                unit_of_work.session.scalar(statement) is not None
                for statement in association_queries
            ):
                raise DomainConflict(
                    "TALENT_IN_USE",
                    "人才仍关联岗位、提名或校准结果，不能删除。",
                )

            unit_of_work.session.delete(talent)
