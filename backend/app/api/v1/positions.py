from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.dependencies.dashboard import get_dashboard_filters
from app.api.dependencies.access import (
    authorize_position,
    get_request_id,
    require_business_reader,
    require_calibration_editor,
    require_explicit_hr_admin,
)
from app.db.session import get_db
from app.schemas.dashboard import PositionFlagUpdate, PositionListItem, PositionPage
from app.schemas.calibration import (
    CalibrationDetailRead,
    CalibrationDraftData,
    CalibrationDraftRead,
    CalibrationLifecycleRequest,
    TalentCardSaveData,
)
from app.schemas.nominations import NominationCreate, NominationMutationRead
from app.schemas.rules import RuleResult
from app.services.dashboard_service import DashboardFilters, DashboardService
from app.services.calibration_service import CalibrationService
from app.services.nomination_service import NominationService
from app.services.rule_service import RuleService
from app.services.auth_service import AuthContext

router = APIRouter(prefix="/positions", tags=["positions"])


@router.get("", response_model=PositionPage)
def list_positions(
    filters: Annotated[DashboardFilters, Depends(get_dashboard_filters)],
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_business_reader)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PositionPage:
    position_ids = None if current_user.all_positions else current_user.position_ids
    return DashboardService(db).list_positions(filters, page, page_size, position_ids)


@router.get("/{position_id}", response_model=PositionListItem)
def get_position(
    position_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_business_reader)],
) -> PositionListItem:
    authorize_position(current_user, position_id)
    return DashboardService(db).get_position(position_id)


@router.patch("/{position_id}/flag", response_model=PositionListItem)
def update_position_flag(
    position_id: UUID,
    payload: PositionFlagUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> PositionListItem:
    authorize_position(current_user, position_id, write=True)
    return DashboardService(db).update_flag(
        position_id,
        payload,
        current_user.actor,
        request_id,
    )


@router.post(
    "/{position_id}/nominations",
    response_model=NominationMutationRead,
    status_code=201,
)
def create_nomination(
    position_id: UUID,
    payload: NominationCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> NominationMutationRead:
    authorize_position(current_user, position_id, write=True)
    return NominationService(db).create(
        position_id, payload, current_user.actor, request_id
    )


@router.get(
    "/{position_id}/talents/{talent_id}/calibration",
    response_model=CalibrationDetailRead,
)
def get_calibration_detail(
    position_id: UUID,
    talent_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_business_reader)],
    year: Annotated[int, Query(ge=2000, le=2100)],
) -> CalibrationDetailRead:
    authorize_position(current_user, position_id)
    return CalibrationService(db).get_detail(
        position_id,
        talent_id,
        year,
        None if current_user.all_positions else current_user.position_ids,
    )


@router.get(
    "/{position_id}/talents/{talent_id}/talent-card",
    response_model=CalibrationDetailRead,
)
def get_incumbent_talent_card(
    position_id: UUID,
    talent_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_business_reader)],
    year: Annotated[int, Query(ge=2000, le=2100)],
) -> CalibrationDetailRead:
    authorize_position(current_user, position_id)
    return CalibrationService(db).get_incumbent_card(
        position_id,
        talent_id,
        year,
        None if current_user.all_positions else current_user.position_ids,
    )


@router.put(
    "/{position_id}/talents/{talent_id}/talent-card/{year}",
    response_model=CalibrationDetailRead,
)
def save_incumbent_talent_card(
    position_id: UUID,
    talent_id: UUID,
    year: Annotated[int, Path(ge=2000, le=2100)],
    payload: TalentCardSaveData,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> CalibrationDetailRead:
    authorize_position(current_user, position_id, write=True)
    return CalibrationService(db).save_incumbent_card(
        position_id,
        talent_id,
        year,
        payload,
        current_user.actor,
        request_id,
        authorized_position_ids=(
            None if current_user.all_positions else current_user.position_ids
        ),
    )


@router.put(
    "/{position_id}/talents/{talent_id}/calibration/{year}",
    response_model=CalibrationDraftRead,
)
def save_calibration_draft(
    position_id: UUID,
    talent_id: UUID,
    year: Annotated[int, Path(ge=2000, le=2100)],
    payload: CalibrationDraftData,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> CalibrationDraftRead:
    authorize_position(current_user, position_id, write=True)
    return CalibrationService(db).save_draft(
        position_id,
        talent_id,
        year,
        payload,
        current_user.actor,
        request_id,
        None if current_user.all_positions else current_user.position_ids,
    )


@router.post(
    "/{position_id}/talents/{talent_id}/calibration/{year}/submit",
    response_model=CalibrationDraftRead,
)
def submit_calibration(
    position_id: UUID,
    talent_id: UUID,
    year: Annotated[int, Path(ge=2000, le=2100)],
    payload: CalibrationLifecycleRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> CalibrationDraftRead:
    authorize_position(current_user, position_id, write=True)
    return CalibrationService(db).submit(
        position_id,
        talent_id,
        year,
        payload,
        current_user.actor,
        request_id,
    )


@router.post(
    "/{position_id}/talents/{talent_id}/calibration/{year}/reopen",
    response_model=CalibrationDraftRead,
)
def reopen_calibration(
    position_id: UUID,
    talent_id: UUID,
    year: Annotated[int, Path(ge=2000, le=2100)],
    payload: CalibrationLifecycleRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_explicit_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> CalibrationDraftRead:
    authorize_position(current_user, position_id, write=True)
    return CalibrationService(db).reopen(
        position_id,
        talent_id,
        year,
        payload,
        current_user.actor,
        request_id,
    )


@router.get("/{position_id}/reminders", response_model=list[RuleResult])
def get_position_reminders(
    position_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_business_reader)],
) -> list[RuleResult]:
    authorize_position(current_user, position_id)
    return RuleService(db).active_reminders(position_id)
