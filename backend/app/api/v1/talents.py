from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies.access import (
    authorize_position,
    get_request_id,
    require_calibration_editor,
    require_hr_admin,
    require_if_match,
)
from app.db.session import get_db
from app.schemas.calibration import (
    AssessmentData,
    AssessmentRead,
    CalibrationDetailRead,
    TalentCardSaveData,
)
from app.models.enums import ReadinessLevel
from app.models.talent import Talent
from app.schemas.nominations import TalentSearchItem
from app.schemas.talents import (
    TalentAdminCreate,
    TalentAdminPage,
    TalentAdminPatch,
    TalentAdminRead,
    SuccessorPoolTalentRead,
)
from app.services.auth_service import AuthContext
from app.services.calibration_service import CalibrationService
from app.services.nomination_service import NominationService
from app.services.talent_service import TalentAdminService

router = APIRouter(prefix="/talents", tags=["talents"])


def _readiness_level(value: str | None) -> ReadinessLevel | None:
    if value is None:
        return None
    try:
        return ReadinessLevel(value)
    except ValueError:
        return None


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
    q: Annotated[str | None, Query(max_length=160)],
    position_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    limit: Annotated[int, Query(ge=1, le=20)] = 20,
) -> list[TalentSearchItem]:
    authorize_position(current_user, position_id, write=True)
    return NominationService(db).search_talents(q or "", position_id, limit)


@router.get("/successor-pool", response_model=list[SuccessorPoolTalentRead])
def list_successor_pool_talents(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
) -> list[SuccessorPoolTalentRead]:
    del current_user
    talents = db.scalars(
        select(Talent)
        .where(Talent.is_active.is_(True), Talent.successor_no.is_not(None))
        .options(selectinload(Talent.nominations))
        .order_by(Talent.successor_no, Talent.id)
    ).all()
    return [
        SuccessorPoolTalentRead(
            id=talent.id,
            successor_no=talent.successor_no,
            display_name=talent.display_name,
            function_name=talent.function_name,
            org_unit=talent.org_unit,
            grade=talent.grade,
            readiness_level=_readiness_level(talent.readiness_recommendation),
            cross_gb=any(
                nomination.cross_gb
                for nomination in talent.nominations
                if not nomination.is_deleted
            ),
            cross_function=any(
                nomination.cross_function
                for nomination in talent.nominations
                if not nomination.is_deleted
            ),
            position_nomination=talent.position_nomination,
        )
        for talent in talents
    ]


@router.get("/{talent_id}/successor-pool-card", response_model=CalibrationDetailRead)
def get_successor_pool_talent_card(
    talent_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    year: Annotated[int, Query(ge=2000, le=2100)],
) -> CalibrationDetailRead:
    del current_user
    return CalibrationService(db).get_successor_pool_card(talent_id, year)


@router.put(
    "/{talent_id}/successor-pool-card/{year}",
    response_model=CalibrationDetailRead,
)
def save_successor_pool_talent_card(
    talent_id: UUID,
    year: Annotated[int, Path(ge=2000, le=2100)],
    payload: TalentCardSaveData,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> CalibrationDetailRead:
    return CalibrationService(db).save_successor_pool_card(
        talent_id,
        year,
        payload,
        current_user.actor,
        request_id,
    )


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
