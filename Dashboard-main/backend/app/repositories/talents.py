from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.talent import Talent
from app.repositories.base import Repository


class TalentRepository(Repository[Talent]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Talent)

    def get_by_employee_ref(self, employee_ref: str) -> Talent | None:
        statement = select(Talent).where(Talent.employee_ref == employee_ref)
        return self.session.scalar(statement)
