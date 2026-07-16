from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.calibration_result import CalibrationResult
from app.repositories.base import Repository


class CalibrationResultRepository(Repository[CalibrationResult]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, CalibrationResult)

    def get_for_context(
        self,
        position_id: UUID,
        talent_id: UUID,
        calibration_year: int,
    ) -> CalibrationResult | None:
        statement = select(CalibrationResult).where(
            CalibrationResult.position_id == position_id,
            CalibrationResult.talent_id == talent_id,
            CalibrationResult.calibration_year == calibration_year,
        )
        return self.session.scalar(statement)
