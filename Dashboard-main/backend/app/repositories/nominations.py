from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.nomination import Nomination
from app.repositories.base import Repository


class NominationRepository(Repository[Nomination]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Nomination)

    def list_for_position(self, position_id: UUID) -> list[Nomination]:
        statement = (
            select(Nomination)
            .where(
                Nomination.position_id == position_id,
                Nomination.is_deleted.is_(False),
            )
            .order_by(Nomination.sort_order, Nomination.created_at)
        )
        return list(self.session.scalars(statement).all())
