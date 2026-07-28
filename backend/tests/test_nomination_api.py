from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.main import app
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.repositories.unit_of_work import UnitOfWork


def seed_nomination_context(
    session_factory: sessionmaker[Session],
) -> dict[str, str]:
    with UnitOfWork(session_factory) as unit_of_work:
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")

        first_talent = unit_of_work.talents.add(
            Talent(
                employee_ref="TEST-SEARCH-SECRET-001",
                display_name="示例搜索人才甲",
                division="AAA",
                function_name="Engineering",
                location="CN",
            )
        )
        second_talent = unit_of_work.talents.add(
            Talent(
                employee_ref="TEST-SEARCH-SECRET-002",
                display_name="示例搜索人才乙",
                division="BBB",
                function_name="Sales",
                location="DE",
            )
        )
        inactive_talent = unit_of_work.talents.add(
            Talent(display_name="示例搜索人才停用", is_active=False)
        )
        position = unit_of_work.positions.add(
            Position(position_code="TEST/NOMINATION-001", division="AAA")
        )
        linked_position = unit_of_work.positions.add(
            Position(position_code="TEST/NOMINATION-002", division="BBB")
        )
        unit_of_work.session.flush()
        unit_of_work.nominations.add(
            Nomination(
                position_id=linked_position.id,
                talent_id=first_talent.id,
                readiness=ReadinessLevel.READY_NOW,
                source_type=NominationSource.DROPDOWN,
                created_by="test-user",
                updated_by="test-user",
            )
        )
        return {
            "position_id": str(position.id),
            "first_talent_id": str(first_talent.id),
            "second_talent_id": str(second_talent.id),
            "inactive_talent_id": str(inactive_talent.id),
        }


def test_talent_search_is_fuzzy_limited_and_minimized(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_nomination_context(session_factory)

    with TestClient(app) as client:
        response = client.get(
            "/api/v1/talents/search",
            params={"q": "人才甲", "position_id": context["position_id"], "limit": 1},
        )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["display_name"] == "示例搜索人才甲"
    assert payload[0]["associated_position_count"] == 1
    assert "employee_ref" not in payload[0]
    assert "TEST-SEARCH-SECRET" not in response.text


def test_talent_search_lists_initial_options_and_rejects_single_character(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_nomination_context(session_factory)

    with TestClient(app) as client:
        short_response = client.get(
            "/api/v1/talents/search",
            params={"q": "A", "position_id": context["position_id"]},
        )
        initial_response = client.get(
            "/api/v1/talents/search",
            params={"q": "", "position_id": context["position_id"]},
        )

    assert short_response.status_code == 422
    assert initial_response.status_code == 200
    assert {item["display_name"] for item in initial_response.json()} == {
        "示例搜索人才甲",
        "示例搜索人才乙",
    }


def test_dropdown_nomination_create_duplicate_and_refresh_recovery(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_nomination_context(session_factory)
    request_body = {
        "readiness": "READY_2_3_YEARS",
        "source_type": "DROPDOWN",
        "talent_id": context["first_talent_id"],
    }

    with TestClient(app) as client:
        created = client.post(
            f"/api/v1/positions/{context['position_id']}/nominations",
            json=request_body,
        )
        duplicate = client.post(
            f"/api/v1/positions/{context['position_id']}/nominations",
            json=request_body,
        )
        refreshed = client.get(f"/api/v1/positions/{context['position_id']}")

    assert created.status_code == 201
    assert created.json()["display_name"] == "示例搜索人才甲"
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "NOMINATION_DUPLICATE"
    assert len(refreshed.json()["nominations"]["ready_2_3_years"]) == 1


def test_manual_nomination_update_move_note_and_delete(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_nomination_context(session_factory)

    with TestClient(app) as client:
        created = client.post(
            f"/api/v1/positions/{context['position_id']}/nominations",
            json={
                "readiness": "READY_NOW",
                "source_type": "MANUAL",
                "manual_input": "  示例手工人才  ",
            },
        )
        nomination_id = created.json()["id"]
        updated = client.patch(
            f"/api/v1/nominations/{nomination_id}",
            json={
                "version": created.json()["version"],
                "readiness": "READY_3_PLUS_YEARS",
                "manual_input": "  示例手工人才更新  ",
                "nomination_note": "  示例备注  ",
                "cross_gb": True,
                "cross_function": True,
                "sort_order": 2,
            },
        )
        deleted = client.delete(
            f"/api/v1/nominations/{nomination_id}",
            headers={"If-Match": str(updated.json()["version"])},
        )
        missing = client.patch(
            f"/api/v1/nominations/{nomination_id}",
            json={"version": updated.json()["version"] + 1, "nomination_note": "不会保存"},
        )

    assert created.status_code == 201
    assert created.json()["manual_input"] == "示例手工人才"
    assert updated.status_code == 200
    assert updated.json()["readiness"] == "READY_3_PLUS_YEARS"
    assert updated.json()["manual_input"] == "示例手工人才更新"
    assert updated.json()["nomination_note"] == "示例备注"
    assert updated.json()["cross_gb"] is True
    assert updated.json()["cross_function"] is True
    assert deleted.status_code == 204
    assert missing.status_code == 404
    with session_factory() as session:
        nomination = session.get(Nomination, nomination_id)
        assert nomination is not None
        assert nomination.is_deleted is True


def test_dropdown_nomination_note_syncs_to_development_action(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_nomination_context(session_factory)

    with TestClient(app) as client:
        created = client.post(
            f"/api/v1/positions/{context['position_id']}/nominations",
            json={
                "readiness": "READY_2_3_YEARS",
                "source_type": "DROPDOWN",
                "talent_id": context["first_talent_id"],
            },
        )
        updated = client.patch(
            f"/api/v1/nominations/{created.json()['id']}",
            json={
                "version": created.json()["version"],
                "nomination_note": "  Fictional development action  ",
                "calibration_year": 2027,
            },
        )
        detail = client.get(
            f"/api/v1/positions/{context['position_id']}/talents/{context['first_talent_id']}/calibration",
            params={"year": 2027},
        )

    assert created.status_code == 201
    assert updated.status_code == detail.status_code == 200
    assert updated.json()["nomination_note"] == "Fictional development action"
    assert detail.json()["meeting_result"]["development_action"] == (
        "Fictional development action"
    )


def test_nomination_failures_do_not_leave_partial_data(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_nomination_context(session_factory)

    with TestClient(app) as client:
        invalid_manual = client.post(
            f"/api/v1/positions/{context['position_id']}/nominations",
            json={
                "readiness": "READY_NOW",
                "source_type": "MANUAL",
                "manual_input": "   ",
            },
        )
        inactive_talent = client.post(
            f"/api/v1/positions/{context['position_id']}/nominations",
            json={
                "readiness": "READY_NOW",
                "source_type": "DROPDOWN",
                "talent_id": context["inactive_talent_id"],
            },
        )

    assert invalid_manual.status_code == 422
    assert inactive_talent.status_code == 404
    with session_factory() as session:
        count = session.scalar(
            select(func.count())
            .select_from(Nomination)
            .where(Nomination.position_id == context["position_id"])
        )
    assert count == 0


def test_nomination_endpoints_are_blocked_outside_local_development(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_nomination_context(session_factory)
    app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="production",
        allow_development_auth=False,
        oidc_issuer="https://login.example.test",
        oidc_audience="spl-dashboard",
        oidc_jwks_url="https://login.example.test/jwks",
    )
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/talents/search",
                params={"q": "示例", "position_id": context["position_id"]},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


def test_nomination_not_found_errors_are_stable(
    session_factory: sessionmaker[Session],
) -> None:
    del session_factory
    with TestClient(app) as client:
        response = client.delete(
            f"/api/v1/nominations/{uuid4()}",
            headers={"If-Match": "1"},
        )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOMINATION_NOT_FOUND"
