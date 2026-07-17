from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.domain_errors import DomainUnauthorized
from app.main import app
from app.models.auth import AppUser, AppUserRole, UserPositionAccess
from app.models.enums import NominationSource, ReadinessLevel, UserRole
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.services.auth_service import (
    OidcJwksUnavailable,
    OidcTokenVerifier,
    RateLimitedPyJWKClient,
    get_jwks_client,
)


ISSUER = "https://login.example.test"
AUDIENCE = "spl-dashboard"
JWKS_URL = f"{ISSUER}/jwks"


@pytest.fixture
def oidc_keys(monkeypatch: pytest.MonkeyPatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    monkeypatch.setattr(
        "app.services.auth_service.PyJWKClient.get_signing_key_from_jwt",
        lambda self, token: SimpleNamespace(key=public_key),
    )
    return private_key


def oidc_settings() -> Settings:
    return Settings(
        app_env="test",
        allow_development_auth=False,
        oidc_issuer=ISSUER,
        oidc_audience=AUDIENCE,
        oidc_jwks_url=JWKS_URL,
    )


def token_for(
    private_key,
    subject: str,
    *,
    omit: tuple[str, ...] = (),
    **overrides: object,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, object] = {
        "sub": subject,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=10),
    }
    payload.update(overrides)
    for claim in omit:
        payload.pop(claim, None)
    return jwt.encode(
        payload,
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )


def authorization(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def seed_role_matrix(session_factory: sessionmaker[Session]) -> dict[str, str]:
    with session_factory() as session:
        first = Position(position_code="RBAC/POSITION-001", division="RBAC")
        second = Position(position_code="RBAC/POSITION-002", division="RBAC")
        talent = Talent(employee_ref="RBAC-TALENT-001", display_name="虚构授权人才")
        available_talent = Talent(
            employee_ref="RBAC-TALENT-002",
            display_name="虚构待提名人才",
        )
        restricted_talent = Talent(
            employee_ref="RBAC-TALENT-003",
            display_name="虚构受限人才",
        )
        session.add_all([first, second, talent, available_talent, restricted_talent])
        session.flush()
        first.incumbent_talent_id = available_talent.id
        second.incumbent_talent_id = restricted_talent.id

        users = {
            "viewer": AppUser(subject="subject-viewer", display_name="虚构查看者"),
            "editor": AppUser(subject="subject-editor", display_name="虚构校准编辑者"),
            "hr": AppUser(subject="subject-hr", display_name="虚构 HR 管理员"),
            "system": AppUser(subject="subject-system", display_name="虚构系统管理员"),
        }
        session.add_all(users.values())
        session.flush()
        session.add_all(
            [
                AppUserRole(user_id=users["viewer"].id, role=UserRole.VIEWER),
                AppUserRole(
                    user_id=users["editor"].id,
                    role=UserRole.CALIBRATION_EDITOR,
                ),
                AppUserRole(user_id=users["hr"].id, role=UserRole.HR_ADMIN),
                AppUserRole(user_id=users["system"].id, role=UserRole.SYSTEM_ADMIN),
                UserPositionAccess(user_id=users["viewer"].id, position_id=first.id),
                UserPositionAccess(user_id=users["editor"].id, position_id=first.id),
                Nomination(
                    position_id=first.id,
                    talent_id=talent.id,
                    readiness=ReadinessLevel.READY_NOW,
                    source_type=NominationSource.DROPDOWN,
                    created_by="rbac-seed",
                    updated_by="rbac-seed",
                ),
                Nomination(
                    position_id=second.id,
                    talent_id=restricted_talent.id,
                    readiness=ReadinessLevel.READY_NOW,
                    source_type=NominationSource.DROPDOWN,
                    created_by="rbac-seed",
                    updated_by="rbac-seed",
                ),
            ]
        )
        session.commit()
        return {
            "first_position": str(first.id),
            "second_position": str(second.id),
            "talent": str(talent.id),
            "available_talent": str(available_talent.id),
            "restricted_talent": str(restricted_talent.id),
            "first_incumbent": str(available_talent.id),
            "second_incumbent": str(restricted_talent.id),
            "first_nomination": str(first.nominations[0].id),
            "second_nomination": str(second.nominations[0].id),
        }


def test_oidc_verifies_signature_expiry_issuer_and_audience(oidc_keys) -> None:
    verifier = OidcTokenVerifier(oidc_settings())
    assert verifier.verify(token_for(oidc_keys, "subject-valid"))["sub"] == "subject-valid"

    expired = token_for(
        oidc_keys,
        "subject-expired",
        exp=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    wrong_issuer = token_for(oidc_keys, "subject-issuer", iss="https://wrong.example.test")
    wrong_audience = token_for(oidc_keys, "subject-audience", aud="wrong-audience")
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    tampered_signature = token_for(other_key, "subject-tampered")
    missing_subject = token_for(oidc_keys, "subject-missing", omit=("sub",))
    missing_issued_at = token_for(oidc_keys, "subject-missing-iat", omit=("iat",))
    missing_kid = jwt.encode(
        {
            "sub": "subject-missing-kid",
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        oidc_keys,
        algorithm="RS256",
    )
    wrong_algorithm = jwt.encode(
        {
            "sub": "subject-wrong-algorithm",
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        "test-only-secret-with-sufficient-length",
        algorithm="HS256",
        headers={"kid": "test-key"},
    )

    for token in (
        expired,
        wrong_issuer,
        wrong_audience,
        tampered_signature,
        missing_subject,
        missing_issued_at,
        missing_kid,
        wrong_algorithm,
    ):
        with pytest.raises(DomainUnauthorized) as captured:
            verifier.verify(token)
        assert captured.value.code == "TOKEN_INVALID"


def test_jwks_client_is_cached_and_connection_failure_fails_closed(
    oidc_keys,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_jwks_client.cache_clear()
    try:
        assert get_jwks_client(JWKS_URL) is get_jwks_client(JWKS_URL)
        assert get_jwks_client.cache_info().hits == 1
    finally:
        get_jwks_client.cache_clear()

    class UnavailableJwksClient:
        def get_signing_key_from_jwt(self, token: str):
            del token
            raise PyJWKClientConnectionError("identity provider unavailable")

    monkeypatch.setattr(
        "app.services.auth_service.get_jwks_client",
        lambda url: UnavailableJwksClient(),
    )
    with pytest.raises(DomainUnauthorized) as captured:
        OidcTokenVerifier(oidc_settings()).verify(
            token_for(oidc_keys, "subject-key-unavailable")
        )
    assert captured.value.code == "OIDC_KEY_UNAVAILABLE"

    class MalformedJwksClient:
        def get_signing_key_from_jwt(self, token: str):
            del token
            raise PyJWKClientError("JWK Set did not contain any usable keys")

    monkeypatch.setattr(
        "app.services.auth_service.get_jwks_client",
        lambda url: MalformedJwksClient(),
    )
    with pytest.raises(DomainUnauthorized) as malformed:
        OidcTokenVerifier(oidc_settings()).verify(
            token_for(oidc_keys, "subject-malformed-jwks")
        )
    assert malformed.value.code == "OIDC_KEY_UNAVAILABLE"


def test_unknown_kid_refresh_is_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    client = RateLimitedPyJWKClient(JWKS_URL)
    known_key = SimpleNamespace(key_id="known-key")
    refresh_calls: list[bool] = []

    def signing_keys(refresh: bool = False):
        refresh_calls.append(refresh)
        return [known_key]

    monkeypatch.setattr(client, "_get_signing_keys", signing_keys)
    assert client.get_signing_key("known-key") is known_key
    with pytest.raises(jwt.InvalidTokenError):
        client.get_signing_key("unknown-key-1")
    with pytest.raises(jwt.InvalidTokenError):
        client.get_signing_key("unknown-key-2")

    assert refresh_calls.count(True) == 1
    assert client.timeout == 5


def test_jwks_fetch_failures_share_circuit_breaker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = RateLimitedPyJWKClient(JWKS_URL)
    fetch_count = 0

    class MalformedJwksResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            del exc_type, exc_value, traceback

        def read(self) -> bytes:
            return b"{"

    def malformed_urlopen(*args, **kwargs):
        nonlocal fetch_count
        del args, kwargs
        fetch_count += 1
        return MalformedJwksResponse()

    monkeypatch.setattr(
        "jwt.jwks_client.urllib.request.urlopen",
        malformed_urlopen,
    )
    with pytest.raises(OidcJwksUnavailable):
        client._get_signing_keys()
    with pytest.raises(OidcJwksUnavailable):
        client._get_signing_keys()

    assert fetch_count == 1


def test_authentication_current_user_and_role_position_matrix(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    app.dependency_overrides[get_settings] = oidc_settings
    try:
        tokens = {
            role: token_for(oidc_keys, f"subject-{role}")
            for role in ("viewer", "editor", "hr", "system")
        }
        card_url = (
            f"/api/v1/positions/{context['first_position']}/talents/"
            f"{context['first_incumbent']}/talent-card"
        )
        with TestClient(app) as client:
            unauthenticated = client.get("/api/v1/positions")
            unauthenticated_card = client.get(card_url, params={"year": 2027})
            viewer_list = client.get(
                "/api/v1/positions", headers=authorization(tokens["viewer"])
            )
            viewer_other = client.get(
                f"/api/v1/positions/{context['second_position']}",
                headers=authorization(tokens["viewer"]),
            )
            viewer_card = client.get(
                card_url,
                params={"year": 2027},
                headers=authorization(tokens["viewer"]),
            )
            viewer_other_card = client.get(
                f"/api/v1/positions/{context['second_position']}/talents/"
                f"{context['second_incumbent']}/talent-card",
                params={"year": 2027},
                headers=authorization(tokens["viewer"]),
            )
            viewer_unknown = client.get(
                "/api/v1/positions/00000000-0000-0000-0000-000000000001",
                headers=authorization(tokens["viewer"]),
            )
            viewer_summary = client.get(
                "/api/v1/dashboard/summary",
                headers=authorization(tokens["viewer"]),
            )
            viewer_write = client.post(
                f"/api/v1/positions/{context['first_position']}/nominations",
                json={
                    "talent_id": context["available_talent"],
                    "readiness": "READY_NOW",
                    "source_type": "DROPDOWN",
                },
                headers=authorization(tokens["viewer"]),
            )
            editor_write = client.post(
                f"/api/v1/positions/{context['first_position']}/nominations",
                json={
                    "talent_id": context["available_talent"],
                    "readiness": "READY_NOW",
                    "source_type": "DROPDOWN",
                },
                headers=authorization(tokens["editor"]),
            )
            editor_other = client.get(
                f"/api/v1/positions/{context['second_position']}",
                headers=authorization(tokens["editor"]),
            )
            viewer_export = client.get(
                "/api/v1/export/excel", headers=authorization(tokens["viewer"])
            )
            hr_list = client.get(
                "/api/v1/positions", headers=authorization(tokens["hr"])
            )
            hr_card = client.get(
                card_url,
                params={"year": 2027},
                headers=authorization(tokens["hr"]),
            )
            hr_audit = client.get(
                "/api/v1/audit", headers=authorization(tokens["hr"])
            )
            system_list = client.get(
                "/api/v1/positions", headers=authorization(tokens["system"])
            )
            system_card = client.get(
                card_url,
                params={"year": 2027},
                headers=authorization(tokens["system"]),
            )
            me = client.get("/api/v1/auth/me", headers=authorization(tokens["viewer"]))
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert unauthenticated.status_code == 401
    assert unauthenticated.headers["www-authenticate"] == "Bearer"
    assert unauthenticated_card.status_code == 401
    assert viewer_list.status_code == 200
    assert viewer_list.json()["total"] == 1
    assert viewer_list.json()["items"][0]["id"] == context["first_position"]
    assert viewer_other.status_code == 403
    assert viewer_card.status_code == 200
    assert viewer_other_card.status_code == 403
    assert viewer_unknown.status_code == 403
    assert viewer_summary.status_code == 200
    assert viewer_summary.json()["total_positions"] == 1
    assert viewer_write.status_code == 403
    assert editor_write.status_code == 201
    assert editor_other.status_code == 403
    assert viewer_export.status_code == 403
    assert hr_list.status_code == 200 and hr_list.json()["total"] == 2
    assert hr_card.status_code == 200
    assert hr_audit.status_code == 200
    assert system_list.status_code == 403
    assert system_card.status_code == 403
    assert me.status_code == 200
    assert me.json()["roles"] == ["VIEWER"]
    assert me.json()["position_ids"] == [context["first_position"]]
    assert "subject" not in me.json()
    assert "token" not in me.json()


def test_viewer_reads_authorized_context_but_all_write_and_admin_paths_are_denied(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    app.dependency_overrides[get_settings] = oidc_settings
    headers = authorization(token_for(oidc_keys, "subject-viewer"))
    try:
        with TestClient(app) as client:
            detail = client.get(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['talent']}/calibration",
                params={"year": 2027},
                headers=headers,
            )
            reminders = client.get(
                f"/api/v1/positions/{context['first_position']}/reminders",
                headers=headers,
            )
            forbidden = [
                client.get(
                    "/api/v1/talents/search",
                    params={"q": "虚构", "position_id": context["first_position"]},
                    headers=headers,
                ),
                client.post(
                    f"/api/v1/positions/{context['first_position']}/nominations",
                    json={
                        "talent_id": context["available_talent"],
                        "readiness": "READY_NOW",
                        "source_type": "DROPDOWN",
                    },
                    headers=headers,
                ),
                client.patch(
                    f"/api/v1/nominations/{context['first_nomination']}",
                    json={"version": 1, "nomination_note": "只读用户不得修改"},
                    headers=headers,
                ),
                client.delete(
                    f"/api/v1/nominations/{context['first_nomination']}",
                    headers={**headers, "If-Match": "1"},
                ),
                client.post(
                    f"/api/v1/nominations/{context['first_nomination']}/restore",
                    headers={**headers, "If-Match": "1"},
                ),
                client.patch(
                    f"/api/v1/talents/{context['talent']}/assessment",
                    json={"version": 0, "cross_division": True},
                    headers=headers,
                ),
                client.put(
                    f"/api/v1/positions/{context['first_position']}/talents/"
                    f"{context['talent']}/calibration/2027",
                    json={"version": 0, "ready_now_result": "不得保存"},
                    headers=headers,
                ),
                client.post(
                    f"/api/v1/positions/{context['first_position']}/talents/"
                    f"{context['talent']}/calibration/2027/submit",
                    json={"version": 1},
                    headers=headers,
                ),
                client.post(
                    f"/api/v1/positions/{context['first_position']}/talents/"
                    f"{context['talent']}/calibration/2027/reopen",
                    json={"version": 1},
                    headers=headers,
                ),
                client.post(
                    "/api/v1/import/excel/preview",
                    files={"file": ("rbac.xlsx", b"invalid", "application/octet-stream")},
                    headers=headers,
                ),
                client.post(
                    "/api/v1/import/excel/commit",
                    json={"preview_token": "x" * 32, "file_sha256": "0" * 64},
                    headers=headers,
                ),
                client.get("/api/v1/export/excel", headers=headers),
                client.get("/api/v1/audit", headers=headers),
            ]
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert detail.status_code == 200
    assert reminders.status_code == 200
    assert all(response.status_code == 403 for response in forbidden)


def test_incumbent_talent_card_write_requires_editor_and_position_access(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    app.dependency_overrides[get_settings] = oidc_settings
    first_url = (
        f"/api/v1/positions/{context['first_position']}/talents/"
        f"{context['first_incumbent']}/talent-card/2027"
    )
    second_url = (
        f"/api/v1/positions/{context['second_position']}/talents/"
        f"{context['second_incumbent']}/talent-card/2027"
    )
    try:
        with TestClient(app) as client:
            viewer = client.put(
                first_url,
                json={"talent": {"version": 1, "display_name": "不应写入"}},
                headers=authorization(token_for(oidc_keys, "subject-viewer")),
            )
            editor = client.put(
                first_url,
                json={
                    "talent": {
                        "version": 1,
                        "display_name": "虚构编辑后现任",
                        "key_to_retain": True,
                    }
                },
                headers=authorization(token_for(oidc_keys, "subject-editor")),
            )
            cross_position = client.put(
                second_url,
                json={"talent": {"version": 1, "display_name": "越权"}},
                headers=authorization(token_for(oidc_keys, "subject-editor")),
            )
            system = client.put(
                first_url,
                json={"talent": {"version": 1, "display_name": "系统管理员不得写入"}},
                headers=authorization(token_for(oidc_keys, "subject-system")),
            )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert viewer.status_code == 403
    assert editor.status_code == 200
    assert editor.json()["talent"]["display_name"] == "虚构编辑后现任"
    assert editor.json()["talent"]["key_to_retain"] is True
    assert "RBAC-TALENT-002" not in editor.text
    assert cross_position.status_code == 403
    assert system.status_code == 403


def test_editor_allowed_surfaces_and_entity_existence_responses_are_indistinguishable(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    app.dependency_overrides[get_settings] = oidc_settings
    headers = authorization(token_for(oidc_keys, "subject-editor"))
    try:
        with TestClient(app) as client:
            detail = client.get(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['talent']}/calibration",
                params={"year": 2027},
                headers=headers,
            )
            reminders = client.get(
                f"/api/v1/positions/{context['first_position']}/reminders",
                headers=headers,
            )
            search = client.get(
                "/api/v1/talents/search",
                params={"q": "虚构", "position_id": context["first_position"]},
                headers=headers,
            )
            created = client.post(
                f"/api/v1/positions/{context['first_position']}/nominations",
                json={
                    "talent_id": context["available_talent"],
                    "readiness": "READY_NOW",
                    "source_type": "DROPDOWN",
                },
                headers=headers,
            )
            updated = client.patch(
                f"/api/v1/nominations/{context['first_nomination']}",
                json={"version": 1, "nomination_note": "虚构授权更新"},
                headers=headers,
            )
            assessment = client.patch(
                f"/api/v1/talents/{context['talent']}/assessment",
                json={"version": 0, "cross_division": True},
                headers=headers,
            )
            draft = client.put(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['talent']}/calibration/2027",
                json={"version": 0, "ready_now_result": "虚构校准结论"},
                headers=headers,
            )
            submitted = client.post(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['talent']}/calibration/2027/submit",
                json={"version": draft.json().get("version", 1)},
                headers=headers,
            )
            deleted = client.delete(
                f"/api/v1/nominations/{created.json().get('id', context['first_nomination'])}",
                headers={**headers, "If-Match": "1"},
            )

            restricted_nomination = client.patch(
                f"/api/v1/nominations/{context['second_nomination']}",
                json={"version": 1, "nomination_note": "越权"},
                headers=headers,
            )
            unknown_nomination = client.patch(
                "/api/v1/nominations/00000000-0000-0000-0000-000000000001",
                json={"version": 1, "nomination_note": "探测"},
                headers=headers,
            )
            restricted_assessment = client.patch(
                f"/api/v1/talents/{context['restricted_talent']}/assessment",
                json={"version": 0, "cross_division": True},
                headers=headers,
            )
            unknown_assessment = client.patch(
                "/api/v1/talents/00000000-0000-0000-0000-000000000001/assessment",
                json={"version": 0, "cross_division": True},
                headers=headers,
            )
            missing_talent = client.get(
                f"/api/v1/positions/{context['first_position']}/talents/"
                "00000000-0000-0000-0000-000000000001/calibration",
                params={"year": 2027},
                headers=headers,
            )
            not_nominated = client.get(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['restricted_talent']}/calibration",
                params={"year": 2027},
                headers=headers,
            )
            admin_only = [
                client.post(
                    f"/api/v1/nominations/{context['first_nomination']}/restore",
                    headers={**headers, "If-Match": "2"},
                ),
                client.post(
                    f"/api/v1/positions/{context['first_position']}/talents/"
                    f"{context['talent']}/calibration/2027/reopen",
                    json={"version": submitted.json().get("version", 2)},
                    headers=headers,
                ),
                client.post(
                    "/api/v1/import/excel/preview",
                    files={"file": ("rbac.xlsx", b"invalid", "application/octet-stream")},
                    headers=headers,
                ),
                client.post(
                    "/api/v1/import/excel/commit",
                    json={"preview_token": "x" * 32, "file_sha256": "0" * 64},
                    headers=headers,
                ),
                client.get("/api/v1/export/excel", headers=headers),
                client.get("/api/v1/audit", headers=headers),
            ]
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert [detail.status_code, reminders.status_code, search.status_code] == [200, 200, 200]
    assert created.status_code == 201
    assert updated.status_code == assessment.status_code == draft.status_code == 200
    assert submitted.status_code == 200
    assert deleted.status_code == 204
    assert restricted_nomination.status_code == unknown_nomination.status_code == 403
    assert restricted_nomination.json()["error"] == unknown_nomination.json()["error"]
    assert restricted_assessment.status_code == unknown_assessment.status_code == 403
    assert restricted_assessment.json()["error"] == unknown_assessment.json()["error"]
    assert missing_talent.status_code == not_nominated.status_code == 404
    assert missing_talent.json()["error"] == not_nominated.json()["error"]
    assert all(response.status_code == 403 for response in admin_only)


def test_editor_cannot_change_shared_assessment_that_affects_unauthorized_position(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    with session_factory() as session:
        session.add(
            Nomination(
                position_id=UUID(context["second_position"]),
                talent_id=UUID(context["talent"]),
                readiness=ReadinessLevel.READY_2_3_YEARS,
                source_type=NominationSource.DROPDOWN,
                created_by="rbac-shared-seed",
                updated_by="rbac-shared-seed",
            )
        )
        session.commit()

    app.dependency_overrides[get_settings] = oidc_settings
    try:
        with TestClient(app) as client:
            denied = client.patch(
                f"/api/v1/talents/{context['talent']}/assessment",
                json={"version": 0, "cross_division": True},
                headers=authorization(token_for(oidc_keys, "subject-editor")),
            )
            allowed = client.patch(
                f"/api/v1/talents/{context['talent']}/assessment",
                json={"version": 0, "cross_division": True},
                headers=authorization(token_for(oidc_keys, "subject-hr")),
            )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "POSITION_ACCESS_DENIED"
    assert allowed.status_code == 200


def test_inactive_position_does_not_block_shared_assessment_edit(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    with session_factory() as session:
        second = session.get(Position, UUID(context["second_position"]))
        assert second is not None
        second.is_active = False
        session.add(
            Nomination(
                position_id=UUID(context["second_position"]),
                talent_id=UUID(context["talent"]),
                readiness=ReadinessLevel.READY_2_3_YEARS,
                source_type=NominationSource.DROPDOWN,
                created_by="rbac-inactive-seed",
                updated_by="rbac-inactive-seed",
            )
        )
        session.commit()

    app.dependency_overrides[get_settings] = oidc_settings
    try:
        with TestClient(app) as client:
            response = client.patch(
                f"/api/v1/talents/{context['talent']}/assessment",
                json={"version": 0, "cross_division": True},
                headers=authorization(token_for(oidc_keys, "subject-editor")),
            )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 200


def test_system_admin_is_denied_every_business_surface(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    app.dependency_overrides[get_settings] = oidc_settings
    headers = authorization(token_for(oidc_keys, "subject-system"))
    try:
        with TestClient(app) as client:
            forbidden = [
                client.get("/api/v1/positions", headers=headers),
                client.get(
                    f"/api/v1/positions/{context['first_position']}", headers=headers
                ),
                client.get(
                    f"/api/v1/positions/{context['first_position']}/talents/"
                    f"{context['talent']}/calibration",
                    params={"year": 2027},
                    headers=headers,
                ),
                client.get(
                    f"/api/v1/positions/{context['first_position']}/reminders",
                    headers=headers,
                ),
                client.get(
                    "/api/v1/talents/search",
                    params={"q": "虚构", "position_id": context["first_position"]},
                    headers=headers,
                ),
                client.post(
                    f"/api/v1/positions/{context['first_position']}/nominations",
                    json={
                        "talent_id": context["available_talent"],
                        "readiness": "READY_NOW",
                        "source_type": "DROPDOWN",
                    },
                    headers=headers,
                ),
                client.patch(
                    f"/api/v1/nominations/{context['first_nomination']}",
                    json={"version": 1, "nomination_note": "拒绝"},
                    headers=headers,
                ),
                client.delete(
                    f"/api/v1/nominations/{context['first_nomination']}",
                    headers={**headers, "If-Match": "1"},
                ),
                client.post(
                    f"/api/v1/nominations/{context['first_nomination']}/restore",
                    headers={**headers, "If-Match": "1"},
                ),
                client.patch(
                    f"/api/v1/talents/{context['talent']}/assessment",
                    json={"version": 0, "cross_division": True},
                    headers=headers,
                ),
                client.put(
                    f"/api/v1/positions/{context['first_position']}/talents/"
                    f"{context['talent']}/calibration/2027",
                    json={"version": 0},
                    headers=headers,
                ),
                client.post(
                    f"/api/v1/positions/{context['first_position']}/talents/"
                    f"{context['talent']}/calibration/2027/submit",
                    json={"version": 1},
                    headers=headers,
                ),
                client.post(
                    f"/api/v1/positions/{context['first_position']}/talents/"
                    f"{context['talent']}/calibration/2027/reopen",
                    json={"version": 1},
                    headers=headers,
                ),
                client.post(
                    "/api/v1/import/excel/preview",
                    files={"file": ("rbac.xlsx", b"invalid", "application/octet-stream")},
                    headers=headers,
                ),
                client.post(
                    "/api/v1/import/excel/commit",
                    json={"preview_token": "x" * 32, "file_sha256": "0" * 64},
                    headers=headers,
                ),
                client.get("/api/v1/export/excel", headers=headers),
                client.get("/api/v1/audit", headers=headers),
            ]
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert all(response.status_code == 403 for response in forbidden)


def test_hr_admin_can_use_business_lifecycle_and_administration_surfaces(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    app.dependency_overrides[get_settings] = oidc_settings
    headers = authorization(token_for(oidc_keys, "subject-hr"))
    try:
        with TestClient(app) as client:
            detail = client.get(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['talent']}/calibration",
                params={"year": 2027},
                headers=headers,
            )
            search = client.get(
                "/api/v1/talents/search",
                params={"q": "虚构", "position_id": context["second_position"]},
                headers=headers,
            )
            updated = client.patch(
                f"/api/v1/nominations/{context['first_nomination']}",
                json={"version": 1, "nomination_note": "虚构 HR 更新"},
                headers=headers,
            )
            assessment = client.patch(
                f"/api/v1/talents/{context['talent']}/assessment",
                json={"version": 0, "cross_function": True},
                headers=headers,
            )
            draft = client.put(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['talent']}/calibration/2027",
                json={"version": 0, "ready_now_result": "虚构 HR 校准结论"},
                headers=headers,
            )
            submitted = client.post(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['talent']}/calibration/2027/submit",
                json={"version": draft.json().get("version", 1)},
                headers=headers,
            )
            reopened = client.post(
                f"/api/v1/positions/{context['first_position']}/talents/"
                f"{context['talent']}/calibration/2027/reopen",
                json={"version": submitted.json().get("version", 2)},
                headers=headers,
            )
            deleted = client.delete(
                f"/api/v1/nominations/{context['first_nomination']}",
                headers={**headers, "If-Match": "2"},
            )
            restored = client.post(
                f"/api/v1/nominations/{context['first_nomination']}/restore",
                headers={**headers, "If-Match": "3"},
            )
            preview = client.post(
                "/api/v1/import/excel/preview",
                files={"file": ("invalid.xlsx", b"invalid", "application/octet-stream")},
                headers=headers,
            )
            commit = client.post(
                "/api/v1/import/excel/commit",
                json={"preview_token": "x" * 32, "file_sha256": "0" * 64},
                headers=headers,
            )
            exported = client.get("/api/v1/export/excel", headers=headers)
            audit = client.get("/api/v1/audit", headers=headers)
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert detail.status_code == search.status_code == 200
    assert updated.status_code == assessment.status_code == draft.status_code == 200
    assert submitted.status_code == reopened.status_code == 200
    assert deleted.status_code == 204
    assert restored.status_code == 200
    assert preview.status_code not in {401, 403}
    assert commit.status_code not in {401, 403}
    assert exported.status_code == audit.status_code == 200


def test_unknown_subject_cross_position_and_production_bypass_are_rejected(
    session_factory: sessionmaker[Session],
    oidc_keys,
) -> None:
    context = seed_role_matrix(session_factory)
    app.dependency_overrides[get_settings] = oidc_settings
    try:
        with TestClient(app) as client:
            unknown = client.get(
                "/api/v1/auth/me",
                headers=authorization(token_for(oidc_keys, "subject-unknown")),
            )
            cross_position_search = client.get(
                "/api/v1/talents/search",
                params={"q": "虚构", "position_id": context["second_position"]},
                headers=authorization(token_for(oidc_keys, "subject-editor")),
            )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert unknown.status_code == 403
    assert cross_position_search.status_code == 403

    normalized_production = Settings(
        app_env=" Production ",
        allow_development_auth=False,
        oidc_issuer=ISSUER,
        oidc_audience=AUDIENCE,
        oidc_jwks_url=JWKS_URL,
    )
    assert normalized_production.app_env == "production"
    with pytest.raises(ValidationError):
        Settings(app_env="prodution", allow_development_auth=False)
    with pytest.raises(ValidationError):
        Settings(
            app_env="staging",
            allow_development_auth=False,
            oidc_issuer=ISSUER,
            oidc_audience=AUDIENCE,
            oidc_jwks_url="http://login.example.test/jwks",
        )
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            allow_development_auth=False,
            oidc_issuer="http://login.example.test",
            oidc_audience=AUDIENCE,
            oidc_jwks_url=JWKS_URL,
        )
    with pytest.raises(ValueError):
        Settings(
            app_env="production",
            allow_development_auth=True,
            oidc_issuer=ISSUER,
            oidc_audience=AUDIENCE,
            oidc_jwks_url=JWKS_URL,
        )
    with pytest.raises(ValueError):
        Settings(app_env="production", allow_development_auth=False)

    production = Settings(
        app_env="production",
        allow_development_auth=False,
        oidc_issuer=ISSUER,
        oidc_audience=AUDIENCE,
        oidc_jwks_url=JWKS_URL,
    )
    app.dependency_overrides[get_settings] = lambda: production
    try:
        with TestClient(app) as client:
            bypass = client.get(
                "/api/v1/audit",
                headers={"X-Local-Role": "admin"},
            )
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert bypass.status_code == 401
