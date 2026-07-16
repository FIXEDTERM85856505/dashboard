from uuid import UUID

from pydantic import BaseModel

from app.models.enums import UserRole


class CurrentUserRead(BaseModel):
    id: UUID | None = None
    display_name: str
    email: str | None = None
    roles: list[UserRole]
    position_ids: list[UUID]
    all_positions: bool
    development_identity: bool = False
