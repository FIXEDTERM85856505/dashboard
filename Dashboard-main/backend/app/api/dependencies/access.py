import re
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.domain_errors import DomainForbidden, DomainInvalid, DomainUnauthorized
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.nomination import Nomination
from app.services.auth_service import AuthContext, AuthService, OidcTokenVerifier


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthContext:
    if credentials is not None:
        if credentials.scheme.lower() != "bearer":
            raise DomainUnauthorized()
        claims = OidcTokenVerifier(settings).verify(credentials.credentials)
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.strip():
            raise DomainUnauthorized("TOKEN_SUBJECT_MISSING", "登录令牌缺少用户标识。")
        return AuthService(db).load_user(subject)

    if settings.app_env == "development" and settings.allow_development_auth:
        return AuthContext(
            user_id=None,
            subject="local-development",
            display_name="本地开发用户",
            email=None,
            roles=frozenset({UserRole.HR_ADMIN}),
            position_ids=frozenset(),
            development_identity=True,
        )
    raise DomainUnauthorized()


def require_business_reader(
    current_user: Annotated[AuthContext, Depends(get_current_user)],
) -> AuthContext:
    if not current_user.can_read_business:
        raise DomainForbidden("BUSINESS_ACCESS_DENIED", "当前角色不能访问业务数据。")
    return current_user


def require_calibration_editor(
    current_user: Annotated[AuthContext, Depends(require_business_reader)],
) -> AuthContext:
    if not current_user.can_edit_calibration:
        raise DomainForbidden("EDIT_PERMISSION_REQUIRED", "当前角色没有编辑权限。")
    return current_user


def require_hr_admin(
    current_user: Annotated[AuthContext, Depends(get_current_user)],
) -> AuthContext:
    if UserRole.HR_ADMIN not in current_user.roles:
        raise DomainForbidden("HR_ADMIN_REQUIRED", "该操作需要 HR Admin 权限。")
    return current_user


def require_explicit_hr_admin(
    current_user: Annotated[AuthContext, Depends(require_hr_admin)],
    local_role: Annotated[str | None, Header(alias="X-Local-Role")] = None,
) -> AuthContext:
    # development 兼容旧的显式管理员测试边界；OIDC 用户只依赖数据库角色。
    if current_user.development_identity and (local_role or "").strip().lower() != "admin":
        raise DomainForbidden("HR_ADMIN_REQUIRED", "该操作需要 HR Admin 权限。")
    return current_user


def authorize_position(
    current_user: AuthContext,
    position_id: UUID,
    *,
    write: bool = False,
) -> None:
    if not current_user.can_read_business:
        raise DomainForbidden("BUSINESS_ACCESS_DENIED", "当前角色不能访问业务数据。")
    if write and not current_user.can_edit_calibration:
        raise DomainForbidden("EDIT_PERMISSION_REQUIRED", "当前角色没有编辑权限。")
    if not current_user.all_positions and position_id not in current_user.position_ids:
        raise DomainForbidden("POSITION_ACCESS_DENIED", "当前用户没有该岗位权限。")


def authorize_nomination(
    current_user: AuthContext,
    db: Session,
    nomination_id: UUID,
    *,
    write: bool,
) -> None:
    if current_user.all_positions:
        authorize_position(current_user, UUID(int=0), write=write)
        return
    position_id = db.scalar(
        select(Nomination.position_id).where(Nomination.id == nomination_id)
    )
    if position_id is None or position_id not in current_user.position_ids:
        raise DomainForbidden("POSITION_ACCESS_DENIED", "当前用户没有该岗位权限。")
    authorize_position(current_user, position_id, write=write)


# 兼容 P2 路由迁移期间的依赖名称，调用方会逐步改为角色语义名称。
def require_local_development(
    current_user: Annotated[AuthContext, Depends(require_calibration_editor)],
) -> str:
    return current_user.actor


def require_local_admin(
    current_user: Annotated[AuthContext, Depends(require_explicit_hr_admin)],
) -> str:
    return current_user.actor


def get_request_id(
    value: Annotated[str | None, Header(alias="X-Request-ID")] = None,
) -> str:
    if value is None:
        return str(uuid4())
    normalized = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", normalized):
        raise DomainInvalid("REQUEST_ID_INVALID", "请求 ID 格式无效。")
    return normalized


def require_if_match(
    value: Annotated[str | None, Header(alias="If-Match")] = None,
) -> int:
    if value is None:
        raise DomainInvalid("VERSION_REQUIRED", "写请求必须提供版本。")
    normalized = value.strip()
    if normalized.startswith("W/"):
        normalized = normalized[2:]
    normalized = normalized.strip('"')
    if not normalized.isdigit() or int(normalized) < 1:
        raise DomainInvalid("VERSION_INVALID", "If-Match 版本格式无效。")
    return int(normalized)
