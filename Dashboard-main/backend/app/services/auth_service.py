from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from threading import Lock
from time import monotonic
from uuid import UUID

import jwt
from jwt import PyJWK, PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.domain_errors import DomainForbidden, DomainUnauthorized
from app.models.auth import AppUser
from app.models.enums import UserRole


@dataclass(frozen=True)
class AuthContext:
    user_id: UUID | None
    subject: str
    display_name: str
    email: str | None
    roles: frozenset[UserRole]
    position_ids: frozenset[UUID]
    development_identity: bool = False

    @property
    def actor(self) -> str:
        return f"user:{self.user_id}" if self.user_id is not None else "local-development"

    @property
    def all_positions(self) -> bool:
        return UserRole.HR_ADMIN in self.roles

    @property
    def can_read_business(self) -> bool:
        return bool(
            self.roles.intersection(
                {UserRole.VIEWER, UserRole.CALIBRATION_EDITOR, UserRole.HR_ADMIN}
            )
        )

    @property
    def can_edit_calibration(self) -> bool:
        return bool(
            self.roles.intersection({UserRole.CALIBRATION_EDITOR, UserRole.HR_ADMIN})
        )


class OidcJwksUnavailable(Exception):
    """身份源密钥集合不可用或格式无效。"""


class RateLimitedPyJWKClient(PyJWKClient):
    unknown_kid_refresh_interval_seconds = 30.0

    def __init__(self, uri: str) -> None:
        super().__init__(uri, cache_jwk_set=True, lifespan=300, timeout=5)
        self._unknown_kid_lock = Lock()
        self._next_unknown_kid_refresh_at = 0.0
        self._fetch_lock = Lock()
        self._fetch_retry_at = 0.0

    def get_signing_key(self, kid: str) -> PyJWK:
        signing_key = self.match_kid(self._get_signing_keys(), kid)
        if signing_key is not None:
            return signing_key

        # 未知 kid 的强制刷新全局限频，避免匿名伪造令牌放大 JWKS 请求。
        with self._unknown_kid_lock:
            signing_key = self.match_kid(self._get_signing_keys(), kid)
            if signing_key is not None:
                return signing_key
            now = monotonic()
            if now < self._next_unknown_kid_refresh_at:
                raise jwt.InvalidTokenError("unknown signing key")
            self._next_unknown_kid_refresh_at = (
                now + self.unknown_kid_refresh_interval_seconds
            )
            signing_key = self.match_kid(
                self._get_signing_keys(refresh=True),
                kid,
            )
            if signing_key is None:
                raise jwt.InvalidTokenError("unknown signing key")
            return signing_key

    def _get_signing_keys(self, refresh: bool = False) -> list[PyJWK]:
        # 所有 JWKS 获取共用故障退避，身份源异常时只让首个请求承担网络超时。
        with self._fetch_lock:
            if monotonic() < self._fetch_retry_at:
                raise OidcJwksUnavailable
            try:
                return super().get_signing_keys(refresh=refresh)
            except Exception as error:
                self._fetch_retry_at = monotonic() + 30.0
                raise OidcJwksUnavailable from error


class OidcTokenVerifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def verify(self, token: str) -> dict[str, object]:
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256":
                raise jwt.InvalidAlgorithmError("unexpected signing algorithm")
            kid = header.get("kid")
            if not isinstance(kid, str) or not kid.strip() or len(kid) > 255:
                raise jwt.InvalidTokenError("missing or invalid signing key id")
            signing_key = get_jwks_client(
                self.settings.oidc_jwks_url
            ).get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self.settings.oidc_audience,
                issuer=self.settings.oidc_issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except (
            OidcJwksUnavailable,
            PyJWKClientConnectionError,
            PyJWKClientError,
        ) as error:
            raise DomainUnauthorized("OIDC_KEY_UNAVAILABLE", "无法验证登录令牌。") from error
        except jwt.PyJWTError as error:
            raise DomainUnauthorized("TOKEN_INVALID", "登录令牌无效或已过期。") from error
        except Exception as error:
            raise DomainUnauthorized("OIDC_KEY_UNAVAILABLE", "无法验证登录令牌。") from error


@lru_cache(maxsize=8)
def get_jwks_client(jwks_url: str) -> RateLimitedPyJWKClient:
    # JWKS 集合缓存降低身份源抖动影响；未知 kid 刷新与获取故障均受限频保护。
    return RateLimitedPyJWKClient(jwks_url)


class AuthService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def load_user(self, subject: str) -> AuthContext:
        user = self.session.scalar(
            select(AppUser)
            .where(AppUser.subject == subject)
            .options(
                selectinload(AppUser.roles),
                selectinload(AppUser.position_access),
            )
        )
        if user is None or not user.is_active:
            raise DomainForbidden("USER_NOT_AUTHORIZED", "当前用户未获得系统访问权限。")
        return AuthContext(
            user_id=user.id,
            subject=user.subject,
            display_name=user.display_name,
            email=user.email,
            roles=frozenset(item.role for item in user.roles),
            position_ids=frozenset(item.position_id for item in user.position_access),
        )
