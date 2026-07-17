from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.main import app
from app.models.calibration_result import CalibrationResult
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.repositories.unit_of_work import UnitOfWork


def seed_calibration_context(
    session_factory: sessionmaker[Session],
) -> dict[str, str]:
    with UnitOfWork(session_factory) as unit_of_work:
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")
        talent = unit_of_work.talents.add(
            Talent(
                employee_ref="TEST-CALIBRATION-SECRET",
                display_name="示例校准人才",
                grade="G7",
                division="AAA",
                function_name="Engineering",
                location="CN",
                performance="Strong",
                retirement_countdown="10+ years",
            )
        )
        unrelated = unit_of_work.talents.add(
            Talent(
                employee_ref="TEST-INCUMBENT-CARD-SECRET",
                display_name="未提名人才",
            )
        )
        first_position = unit_of_work.positions.add(
            Position(
                position_code="AAA/CALIBRATION-001",
                position_name="第一校准岗位",
                division="AAA",
            )
        )
        second_position = unit_of_work.positions.add(
            Position(
                position_code="BBB/CALIBRATION-002",
                position_name="第二校准岗位",
                division="BBB",
            )
        )
        unit_of_work.session.flush()
        first_position.incumbent_talent_id = unrelated.id
        for position in (first_position, second_position):
            unit_of_work.nominations.add(
                Nomination(
                    position_id=position.id,
                    talent_id=talent.id,
                    readiness=ReadinessLevel.READY_NOW,
                    source_type=NominationSource.DROPDOWN,
                    created_by="test-user",
                    updated_by="test-user",
                )
            )
        return {
            "talent_id": str(talent.id),
            "unrelated_id": str(unrelated.id),
            "first_position_id": str(first_position.id),
            "second_position_id": str(second_position.id),
        }


def detail_url(position_id: str, talent_id: str, year: int = 2027) -> str:
    return f"/api/v1/positions/{position_id}/talents/{talent_id}/calibration?year={year}"


def test_calibration_detail_aggregates_minimized_context(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    with TestClient(app) as client:
        response = client.get(
            detail_url(context["first_position_id"], context["talent_id"])
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["position"]["position_code"] == "AAA/CALIBRATION-001"
    assert payload["talent"]["display_name"] == "示例校准人才"
    assert payload["nominations"][0]["readiness"] == "READY_NOW"
    assert payload["meeting_result"]["calibration_year"] == 2027
    assert payload["meeting_result"]["meeting_status"] == "DRAFT"
    statuses = {item["code"]: item["status"] for item in payload["checks"]}
    assert statuses["PERFORMANCE"] == "MEET"
    assert statuses["RETIREMENT"] == "MEET"
    assert statuses["TP_INFO"] == "NOT_AVAILABLE"
    assert "employee_ref" not in payload["talent"]
    assert "TEST-CALIBRATION-SECRET" not in response.text


def test_calibration_context_errors_and_year_validation(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    with TestClient(app) as client:
        missing_position = client.get(detail_url(str(uuid4()), context["talent_id"]))
        missing_talent = client.get(
            detail_url(context["first_position_id"], str(uuid4()))
        )
        not_nominated = client.get(
            detail_url(context["first_position_id"], context["unrelated_id"])
        )
        invalid_year = client.get(
            detail_url(context["first_position_id"], context["talent_id"], 1999)
        )

    assert missing_position.json()["error"]["code"] == "POSITION_NOT_FOUND"
    assert missing_talent.status_code == not_nominated.status_code == 404
    assert missing_talent.json()["error"] == not_nominated.json()["error"]
    assert missing_talent.json()["error"] == {
        "code": "CALIBRATION_CONTEXT_NOT_FOUND",
        "message": "校准上下文不存在。",
    }
    assert invalid_year.status_code == 422


def test_incumbent_talent_card_allows_only_current_incumbent(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    position_id = context["first_position_id"]
    incumbent_id = context["unrelated_id"]
    nominated_id = context["talent_id"]
    card_url = (
        f"/api/v1/positions/{position_id}/talents/"
        f"{incumbent_id}/talent-card"
    )
    unrelated_url = (
        f"/api/v1/positions/{position_id}/talents/"
        f"{nominated_id}/talent-card"
    )

    with TestClient(app) as client:
        card = client.get(card_url, params={"year": 2027})
        unrelated = client.get(unrelated_url, params={"year": 2027})
        missing = client.get(
            f"/api/v1/positions/{position_id}/talents/{uuid4()}/talent-card",
            params={"year": 2027},
        )
        existing_calibration = client.get(detail_url(position_id, incumbent_id))

    assert card.status_code == 200
    payload = card.json()
    assert payload["talent"]["id"] == incumbent_id
    assert payload["nominations"] == []
    assert payload["meeting_result"]["calibration_year"] == 2027
    assert "employee_ref" not in payload["talent"]
    assert "TEST-INCUMBENT-CARD-SECRET" not in card.text

    expected_error = {
        "code": "TALENT_CARD_CONTEXT_NOT_FOUND",
        "message": "人才卡片上下文不存在。",
    }
    assert unrelated.status_code == missing.status_code == 404
    assert unrelated.json()["error"] == missing.json()["error"] == expected_error
    assert existing_calibration.status_code == 404
    assert existing_calibration.json()["error"]["code"] == (
        "CALIBRATION_CONTEXT_NOT_FOUND"
    )


def test_shared_assessment_is_visible_from_each_position(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    with TestClient(app) as client:
        saved = client.patch(
            f"/api/v1/talents/{context['talent_id']}/assessment",
            json={
                "version": 0,
                "competency_leadership": "  示例领导力评估  ",
                "cross_division": True,
                "movement_notes": "共享说明",
            },
        )
        first = client.get(
            detail_url(context["first_position_id"], context["talent_id"])
        )
        second = client.get(
            detail_url(context["second_position_id"], context["talent_id"])
        )

    assert saved.status_code == 200
    assert saved.json()["competency_leadership"] == "示例领导力评估"
    assert first.json()["assessment"] == second.json()["assessment"]
    assert second.json()["assessment"]["cross_division"] is True


def test_draft_put_is_idempotent_and_isolated_by_position(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    first_url = (
        f"/api/v1/positions/{context['first_position_id']}/talents/"
        f"{context['talent_id']}/calibration/2027"
    )
    second_url = (
        f"/api/v1/positions/{context['second_position_id']}/talents/"
        f"{context['talent_id']}/calibration/2027"
    )
    with TestClient(app) as client:
        first_save = client.put(first_url, json={"version": 0, "ready_now_result": "第一岗位草稿"})
        repeated = client.put(first_url, json={"version": first_save.json()["version"], "ready_now_result": "第一岗位草稿更新"})
        second_save = client.put(second_url, json={"version": 0, "ready_now_result": "第二岗位草稿"})
        first_read = client.get(
            detail_url(context["first_position_id"], context["talent_id"])
        )
        second_read = client.get(
            detail_url(context["second_position_id"], context["talent_id"])
        )

    assert first_save.status_code == 200
    assert repeated.status_code == 200
    assert second_save.status_code == 200
    assert first_read.json()["meeting_result"]["ready_now_result"] == "第一岗位草稿更新"
    assert second_read.json()["meeting_result"]["ready_now_result"] == "第二岗位草稿"
    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(CalibrationResult))
    assert count == 2


def test_draft_rejects_unrelated_talent_without_partial_write(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    with TestClient(app) as client:
        response = client.put(
            f"/api/v1/positions/{context['first_position_id']}/talents/"
            f"{context['unrelated_id']}/calibration/2027",
            json={"version": 0, "development_action": "不应保存"},
        )

    assert response.status_code == 404
    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(CalibrationResult))
    assert count == 0
