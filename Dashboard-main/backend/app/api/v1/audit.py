from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies.access import require_explicit_hr_admin
from app.db.session import get_db
from app.schemas.audit import AuditLogPage
from app.services.audit_service import AuditService
from app.services.auth_service import AuthContext

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=AuditLogPage)
def list_audit_logs(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_explicit_hr_admin)],
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    actor: Annotated[str | None, Query(max_length=160)] = None,
    entity_type: Annotated[str | None, Query(max_length=40)] = None,
    action: Annotated[str | None, Query(max_length=40)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AuditLogPage:
    del current_user
    return AuditService(db).list_logs(
        start_at=start_at,
        end_at=end_at,
        actor=actor,
        entity_type=entity_type,
        action=action,
        page=page,
        page_size=page_size,
    )
