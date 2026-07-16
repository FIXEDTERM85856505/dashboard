from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.position import Position
from app.repositories.base import Repository


class PositionRepository(Repository[Position]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Position)

    def get_by_code(self, position_code: str) -> Position | None:
        statement = select(Position).where(Position.position_code == position_code)
        return self.session.scalar(statement)
