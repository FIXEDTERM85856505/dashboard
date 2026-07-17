from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies.access import (
    authorize_position,
    get_request_id,
    require_calibration_editor,
    require_hr_admin,
    require_if_match,
)
from app.db.session import get_db
from app.schemas.calibration import AssessmentData, AssessmentRead
from app.schemas.nominations import TalentSearchItem
from app.schemas.talents import (
    TalentAdminCreate,
    TalentAdminPage,
    TalentAdminPatch,
    TalentAdminRead,
)
from app.services.auth_service import AuthContext
from app.services.calibration_service import CalibrationService
from app.services.nomination_service import NominationService
from app.services.talent_service import TalentAdminService

router = APIRouter(prefix="/talents", tags=["talents"])


@router.get("", response_model=TalentAdminPage)
def list_talents(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    q: Annotated[str | None, Query(max_length=160)] = None,
    is_active: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> TalentAdminPage:
    del current_user
    return TalentAdminService(db).list(
        query=q,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@router.post(
    "",
    response_model=TalentAdminRead,
    status_code=status.HTTP_201_CREATED,
)
def create_talent(
    payload: TalentAdminCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> TalentAdminRead:
    return TalentAdminService(db).create(
        payload,
        current_user.actor,
        request_id,
    )


@router.get("/search", response_model=list[TalentSearchItem])
def search_talents(
    q: Annotated[str, Query(min_length=2, max_length=160)],
    position_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    limit: Annotated[int, Query(ge=1, le=20)] = 20,
) -> list[TalentSearchItem]:
    authorize_position(current_user, position_id, write=True)
    return NominationService(db).search_talents(q, position_id, limit)


@router.patch("/{talent_id}", response_model=TalentAdminRead)
def update_talent(
    talent_id: UUID,
    payload: TalentAdminPatch,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> TalentAdminRead:
    return TalentAdminService(db).update(
        talent_id,
        payload,
        current_user.actor,
        request_id,
    )


@router.delete("/{talent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_talent(
    talent_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    expected_version: Annotated[int, Depends(require_if_match)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> Response:
    TalentAdminService(db).delete(
        talent_id,
        expected_version,
        current_user.actor,
        request_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{talent_id}/assessment", response_model=AssessmentRead)
def save_talent_assessment(
    talent_id: UUID,
    payload: AssessmentData,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> AssessmentRead:
    return CalibrationService(db).save_assessment(
        talent_id,
        payload,
        current_user.actor,
        request_id,
        authorized_position_ids=(
            None if current_user.all_positions else current_user.position_ids
        ),
    )
