from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies.access import (
    authorize_position,
    authorize_nomination,
    get_request_id,
    require_if_match,
    require_calibration_editor,
    require_explicit_hr_admin,
)
from app.db.session import get_db
from app.schemas.nominations import NominationMutationRead, NominationPatch
from app.services.nomination_service import NominationService
from app.services.auth_service import AuthContext

router = APIRouter(prefix="/nominations", tags=["nominations"])


@router.patch("/{nomination_id}", response_model=NominationMutationRead)
def update_nomination(
    nomination_id: UUID,
    payload: NominationPatch,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> NominationMutationRead:
    authorize_nomination(current_user, db, nomination_id, write=True)
    if payload.position_id is not None:
        authorize_position(current_user, payload.position_id, write=True)
    return NominationService(db).update(
        nomination_id, payload, current_user.actor, request_id
    )


@router.delete("/{nomination_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_nomination(
    nomination_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
    expected_version: Annotated[int, Depends(require_if_match)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> Response:
    authorize_nomination(current_user, db, nomination_id, write=True)
    NominationService(db).delete(
        nomination_id,
        expected_version,
        current_user.actor,
        request_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{nomination_id}/restore", response_model=NominationMutationRead)
def restore_nomination(
    nomination_id: UUID,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[AuthContext, Depends(require_explicit_hr_admin)],
    expected_version: Annotated[int, Depends(require_if_match)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> NominationMutationRead:
    return NominationService(db).restore(
        nomination_id,
        expected_version,
        current_user.actor,
        request_id,
    )
