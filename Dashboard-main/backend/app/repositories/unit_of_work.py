from types import TracebackType
from typing import Callable

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.domain_errors import translate_integrity_error
from app.db.session import SessionLocal
from app.repositories.calibration_results import CalibrationResultRepository
from app.repositories.nominations import NominationRepository
from app.repositories.positions import PositionRepository
from app.repositories.talents import TalentRepository


class UnitOfWork:
    def __init__(self, session_factory: Callable[[], Session] = SessionLocal) -> None:
        self.session_factory = session_factory
        self.session: Session | None = None

    def __enter__(self) -> "UnitOfWork":
        self.session = self.session_factory()
        self.positions = PositionRepository(self.session)
        self.talents = TalentRepository(self.session)
        self.nominations = NominationRepository(self.session)
        self.calibration_results = CalibrationResultRepository(self.session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        del exc_value, traceback
        if self.session is None:
            return False

        try:
            if exc_type is None:
                self.commit()
            else:
                self.rollback()
        finally:
            self.session.close()

        return False

    def commit(self) -> None:
        if self.session is None:
            raise RuntimeError("UnitOfWork 尚未进入事务上下文。")

        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise translate_integrity_error(error) from error

    def rollback(self) -> None:
        if self.session is not None:
            self.session.rollback()
