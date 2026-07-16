from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies.access import get_current_user
from app.schemas.auth import CurrentUserRead
from app.services.auth_service import AuthContext


router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me", response_model=CurrentUserRead)
def get_me(
    current_user: Annotated[AuthContext, Depends(get_current_user)],
) -> CurrentUserRead:
    return CurrentUserRead(
        id=current_user.user_id,
        display_name=current_user.display_name,
        email=current_user.email,
        roles=sorted(current_user.roles, key=lambda role: role.value),
        position_ids=sorted(current_user.position_ids, key=str),
        all_positions=current_user.all_positions,
        development_identity=current_user.development_identity,
    )
