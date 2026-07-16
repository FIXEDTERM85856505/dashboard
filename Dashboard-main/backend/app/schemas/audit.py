from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class AuditLogRead(BaseModel):
    id: UUID
    entity_type: str
    entity_id: UUID
    action: str
    actor: str
    request_id: str
    changes: dict[str, object]
    created_at: datetime


class AuditLogPage(BaseModel):
    items: list[AuditLogRead] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    total_pages: int
