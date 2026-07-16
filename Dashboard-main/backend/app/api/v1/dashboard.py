from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies.dashboard import get_dashboard_filters
from app.api.dependencies.access import require_business_reader
from app.db.session import get_db
from app.schemas.dashboard import DashboardSummary
from app.services.dashboard_service import DashboardFilters, DashboardService
from app.services.auth_service import AuthContext

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def get_summary(
    filters: Annotated[DashboardFilters, Depends(get_dashboard_filters)],
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_business_reader)],
) -> DashboardSummary:
    position_ids = None if current_user.all_positions else current_user.position_ids
    return DashboardService(db).get_authorized_summary(filters, position_ids)
