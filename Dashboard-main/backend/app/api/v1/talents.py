from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies.access import (
    authorize_position,
    get_request_id,
    require_calibration_editor,
)
from app.db.session import get_db
from app.schemas.nominations import TalentSearchItem
from app.schemas.calibration import AssessmentData, AssessmentRead
from app.services.calibration_service import CalibrationService
from app.services.nomination_service import NominationService
from app.services.auth_service import AuthContext

router = APIRouter(prefix="/talents", tags=["talents"])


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
