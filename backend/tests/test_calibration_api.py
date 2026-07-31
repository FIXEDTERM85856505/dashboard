from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.main import app
from app.models.audit_log import AuditLog
from app.models.calibration_readiness_tracking import CalibrationReadinessTracking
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
                position_nomination="2027 ready for 第一校准岗位",
                readiness_recommendation=ReadinessLevel.READY_2_3_YEARS.value,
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
    assert (
        payload["talent"]["position_nomination"]
        == "2027 ready for 第一校准岗位"
    )
    assert (
        payload["talent"]["readiness_recommendation"]
        == "READY_2_3_YEARS"
    )
    assert payload["nominations"][0]["readiness"] == "READY_NOW"
    assert payload["meeting_result"]["calibration_year"] == 2027
    assert [row["readiness"] for row in payload["meeting_result"]["readiness_tracking"]] == [
        "READY_NOW",
        "READY_2_3_YEARS",
        "READY_3_PLUS_YEARS",
    ]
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


def test_talent_card_allows_current_incumbent_and_nominated_talent(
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
    nominated_url = (
        f"/api/v1/positions/{position_id}/talents/"
        f"{nominated_id}/talent-card"
    )

    with TestClient(app) as client:
        card = client.get(card_url, params={"year": 2027})
        nominated = client.get(nominated_url, params={"year": 2027})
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
    assert nominated.status_code == 200
    assert nominated.json()["talent"]["id"] == nominated_id
    assert nominated.json()["talent_nominations"][0]["position_id"] == position_id
    assert missing.status_code == 404
    assert missing.json()["error"] == expected_error
    assert existing_calibration.status_code == 404
    assert existing_calibration.json()["error"]["code"] == (
        "CALIBRATION_CONTEXT_NOT_FOUND"
    )


def test_incumbent_talent_card_aggregate_save_updates_dashboard_and_is_atomic(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    position_id = context["first_position_id"]
    incumbent_id = context["unrelated_id"]
    card_url = (
        f"/api/v1/positions/{position_id}/talents/{incumbent_id}/talent-card"
    )
    save_url = f"{card_url}/2027"

    with TestClient(app) as client:
        initial = client.get(card_url, params={"year": 2027})
        assert initial.status_code == 200
        initial_payload = initial.json()
        saved = client.put(
            save_url,
            json={
                "talent": {
                    "version": initial_payload["talent"]["version"],
                    "display_name": "虚构更新现任",
                    "grade": "G8",
                    "division": "NEW",
                    "function_name": "Operations",
                    "location": "CN",
                    "current_position_since": "2024-01-01",
                    "tenure_count": "2 years",
                    "key_to_retain": True,
                },
                "position": {
                    "version": initial_payload["position"]["version"],
                    "position_name": "虚构更新岗位",
                    "division": "NEW",
                    "function_name": "Operations",
                    "location": "CN",
                    "span_of_control": 8,
                },
                "assessment": {
                    "version": initial_payload["assessment"]["version"],
                    "competency_leadership": "虚构评估更新",
                    "cross_division": True,
                },
                "meeting_result": {
                    "version": initial_payload["meeting_result"]["version"],
                    "ready_now_result": "Yes",
                    "development_action": "虚构发展行动",
                    "readiness_tracking": [
                        {
                            "readiness": "READY_NOW",
                            "next_step_development": "准备承担目标岗位",
                            "cross_gb": True,
                            "cross_function": False,
                            "position_mapping_id": context["second_position_id"],
                            "movement_year": "2028",
                            "follow_up_action": "季度回顾",
                            "responsible": "虚构负责人",
                            "tracking_time": "2028-Q1",
                        },
                        {"readiness": "READY_2_3_YEARS"},
                        {"readiness": "READY_3_PLUS_YEARS"},
                    ],
                },
            },
        )
        dashboard = client.get(f"/api/v1/positions/{position_id}")
        stale = client.put(
            save_url,
            json={
                "talent": {
                    "version": saved.json()["talent"]["version"],
                    "display_name": "不应写入",
                },
                "position": {
                    "version": initial_payload["position"]["version"],
                    "position_name": "不应写入",
                },
            },
        )
        reloaded = client.get(card_url, params={"year": 2027})

    with session_factory() as session:
        result = session.scalar(
            select(CalibrationResult).where(
                CalibrationResult.position_id == position_id,
                CalibrationResult.talent_id == incumbent_id,
                CalibrationResult.calibration_year == 2027,
            )
        )
        assert result is not None
        tracking_rows = list(
            session.scalars(
                select(CalibrationReadinessTracking).where(
                    CalibrationReadinessTracking.calibration_result_id == result.id
                )
            ).all()
        )
        assert len(tracking_rows) == 3
        ready_now_tracking = next(
            row for row in tracking_rows if row.readiness == ReadinessLevel.READY_NOW
        )
        assert str(ready_now_tracking.position_mapping_id) == context["second_position_id"]
        assert ready_now_tracking.next_step_development == "准备承担目标岗位"
        result.meeting_status = "SUBMITTED"
        result.version += 1
        session.commit()

    with TestClient(app) as client:
        submitted_write = client.put(
            save_url,
            json={
                "talent": {
                    "version": saved.json()["talent"]["version"],
                    "display_name": "提交后不应写入",
                },
                "meeting_result": {
                    "version": saved.json()["meeting_result"]["version"] + 1,
                    "ready_now_result": "不应写入",
                },
            },
        )
        submitted_reloaded = client.get(card_url, params={"year": 2027})

    assert saved.status_code == 200
    payload = saved.json()
    assert payload["talent"]["display_name"] == "虚构更新现任"
    assert payload["talent"]["key_to_retain"] is True
    assert payload["talent"]["version"] == initial_payload["talent"]["version"] + 1
    assert payload["position"]["position_name"] == "虚构更新岗位"
    assert payload["position"]["span_of_control"] == 8
    assert payload["position"]["version"] == initial_payload["position"]["version"] + 1
    assert payload["assessment"]["competency_leadership"] == "虚构评估更新"
    assert payload["meeting_result"]["ready_now_result"] == "Yes"
    saved_tracking = payload["meeting_result"]["readiness_tracking"]
    assert saved_tracking[0] == {
        "readiness": "READY_NOW",
        "nomination_id": None,
        "next_step_development": "准备承担目标岗位",
        "cross_gb": True,
        "cross_function": False,
        "position_mapping_id": context["second_position_id"],
        "position_mapping": None,
        "movement_year": "2028",
        "follow_up_action": "季度回顾",
        "responsible": "虚构负责人",
        "tracking_time": "2028-Q1",
    }
    assert dashboard.status_code == 200
    assert dashboard.json()["incumbent_name"] == "虚构更新现任"
    assert "TEST-INCUMBENT-CARD-SECRET" not in saved.text

    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    assert reloaded.json()["talent"]["display_name"] == "虚构更新现任"
    assert reloaded.json()["position"]["position_name"] == "虚构更新岗位"
    assert reloaded.json()["meeting_result"]["readiness_tracking"] == saved_tracking
    assert submitted_write.status_code == 409
    assert submitted_write.json()["error"]["code"] == "CALIBRATION_SUBMITTED_READ_ONLY"
    assert submitted_reloaded.json()["talent"]["display_name"] == "虚构更新现任"
    assert submitted_reloaded.json()["meeting_result"]["meeting_status"] == "SUBMITTED"

    with session_factory() as session:
        audit_logs = list(session.scalars(select(AuditLog)).all())
        audit_types = {item.entity_type for item in audit_logs}
    assert {
        "TALENT",
        "POSITION",
        "ASSESSMENT",
        "CALIBRATION_RESULT",
        "CALIBRATION_READINESS_TRACKING",
    }.issubset(
        audit_types
    )
    changes = [item.changes for item in audit_logs]
    assert all("虚构更新现任" not in str(item) for item in changes)
    assert all("虚构评估更新" not in str(item) for item in changes)
    assert all("虚构发展行动" not in str(item) for item in changes)


def test_talent_card_saves_independent_tracking_rows_for_each_position(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    card_url = (
        f"/api/v1/positions/{context['first_position_id']}/talents/"
        f"{context['talent_id']}/talent-card"
    )

    with TestClient(app) as client:
        initial = client.get(card_url, params={"year": 2027})
        assert initial.status_code == 200
        payload = initial.json()
        nomination_ids = [item["id"] for item in payload["talent_nominations"]]
        assert len(nomination_ids) == 2
        saved = client.put(
            f"{card_url}/2027",
            json={
                "meeting_result": {
                    "version": payload["meeting_result"]["version"],
                    "readiness_tracking": [
                        {
                            "readiness": "READY_NOW",
                            "nomination_id": nomination_ids[0],
                            "next_step_development": "第一岗位发展计划",
                            "position_mapping": "第一岗位映射",
                            "movement_year": "2027",
                            "follow_up_action": "第一岗位跟进",
                            "responsible": "负责人甲",
                            "tracking_time": "2027-Q1",
                        },
                        {
                            "readiness": "READY_NOW",
                            "nomination_id": nomination_ids[1],
                            "next_step_development": "第二岗位发展计划",
                            "position_mapping": "第二岗位映射",
                            "movement_year": "2028",
                            "follow_up_action": "第二岗位跟进",
                            "responsible": "负责人乙",
                            "tracking_time": "2028-Q1",
                        },
                    ],
                }
            },
        )

    assert saved.status_code == 200
    rows = {
        row["nomination_id"]: row
        for row in saved.json()["meeting_result"]["readiness_tracking"]
    }
    assert rows[nomination_ids[0]]["position_mapping"] == "第一岗位映射"
    assert rows[nomination_ids[0]]["responsible"] == "负责人甲"
    assert rows[nomination_ids[1]]["position_mapping"] == "第二岗位映射"
    assert rows[nomination_ids[1]]["responsible"] == "负责人乙"

    with session_factory() as session:
        stored_rows = list(session.scalars(select(CalibrationReadinessTracking)).all())
    assert len(stored_rows) == 2
    assert {str(row.nomination_id) for row in stored_rows} == set(nomination_ids)


def test_successor_pool_tracking_survives_reload_and_meeting_excel_export(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    talent_id = UUID(context["talent_id"])
    with session_factory() as session:
        talent = session.get(Talent, talent_id)
        assert talent is not None
        talent.successor_no = "S-CALIBRATION-001"
        session.commit()

    card_url = f"/api/v1/talents/{talent_id}/successor-pool-card"
    with TestClient(app) as client:
        initial = client.get(card_url, params={"year": 2027})
        assert initial.status_code == 200
        assignments = {
            item["position_code"]: item
            for item in initial.json()["talent_nominations"]
        }
        assert set(assignments) == {
            "AAA/CALIBRATION-001",
            "BBB/CALIBRATION-002",
        }

        saved = client.put(
            f"{card_url}/2027",
            json={
                "meeting_result": {
                    "version": 0,
                    "readiness_tracking": [
                        {
                            "readiness": "READY_NOW",
                            "nomination_id": assignments[
                                "AAA/CALIBRATION-001"
                            ]["id"],
                            "next_step_development": "Plan Alpha",
                            "position_mapping": "Mapped Alpha",
                            "movement_year": "2027",
                            "follow_up_action": "Follow Alpha",
                            "responsible": "Owner Alpha",
                            "tracking_time": "2027-Q1",
                        },
                        {
                            "readiness": "READY_NOW",
                            "nomination_id": assignments[
                                "BBB/CALIBRATION-002"
                            ]["id"],
                            "next_step_development": "Plan Beta",
                            "position_mapping": "Mapped Beta",
                            "movement_year": "2028",
                            "follow_up_action": "Follow Beta",
                            "responsible": "Owner Beta",
                            "tracking_time": "2028-Q2",
                        },
                    ],
                }
            },
        )
        reloaded = client.get(card_url, params={"year": 2027})
        exported = client.get("/api/v1/export/meeting-dashboard/excel")

    assert saved.status_code == 200
    assert reloaded.status_code == 200
    saved_rows = {
        row["nomination_id"]: row
        for row in saved.json()["meeting_result"]["readiness_tracking"]
    }
    reloaded_rows = {
        row["nomination_id"]: row
        for row in reloaded.json()["meeting_result"]["readiness_tracking"]
    }
    assert reloaded_rows == saved_rows

    with session_factory() as session:
        stored_contexts = session.execute(
            select(
                CalibrationReadinessTracking.nomination_id,
                CalibrationResult.position_id,
                Nomination.position_id,
            )
            .join(
                CalibrationResult,
                CalibrationReadinessTracking.calibration_result_id
                == CalibrationResult.id,
            )
            .join(
                Nomination,
                CalibrationReadinessTracking.nomination_id == Nomination.id,
            )
            .where(
                CalibrationResult.talent_id == talent_id,
                CalibrationResult.calibration_year == 2027,
            )
        ).all()
    assert len(stored_contexts) == 2
    assert all(
        result_position_id == nomination_position_id
        for _, result_position_id, nomination_position_id in stored_contexts
    )

    assert exported.status_code == 200
    workbook = load_workbook(BytesIO(exported.content), data_only=True)
    talent_sheet = workbook["Export-Talent"]
    headers = [cell.value for cell in talent_sheet[1]]
    exported_rows = [
        dict(zip(headers, (cell.value for cell in row), strict=True))
        for row in talent_sheet.iter_rows(min_row=2)
        if row[2].value == "TEST-CALIBRATION-SECRET"
    ]
    workbook.close()
    rows_by_position = {
        row["Successor for Position"]: row for row in exported_rows
    }
    assert set(rows_by_position) == set(assignments)
    expected_tracking = {
        "AAA/CALIBRATION-001": {
            "Next Step Development": "Plan Alpha",
            "Position Mapping": "Mapped Alpha",
            "Year of Movement(plan)": "2027",
            "Follow Up Action": "Follow Alpha",
            "Responsible": "Owner Alpha",
            "Tracking Time": "2027-Q1",
        },
        "BBB/CALIBRATION-002": {
            "Next Step Development": "Plan Beta",
            "Position Mapping": "Mapped Beta",
            "Year of Movement(plan)": "2028",
            "Follow Up Action": "Follow Beta",
            "Responsible": "Owner Beta",
            "Tracking Time": "2028-Q2",
        },
    }
    for position_code, expected in expected_tracking.items():
        assert {
            column: rows_by_position[position_code][column]
            for column in expected
        } == expected


def test_incumbent_talent_card_concurrent_profile_writes_allow_one_winner(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    position_id = context["first_position_id"]
    incumbent_id = context["unrelated_id"]
    card_url = (
        f"/api/v1/positions/{position_id}/talents/{incumbent_id}/talent-card"
    )
    save_url = f"{card_url}/2027"

    with TestClient(app) as client:
        initial = client.get(card_url, params={"year": 2027})
    assert initial.status_code == 200
    version = initial.json()["talent"]["version"]

    def save_from_client(display_name: str) -> tuple[int, dict[str, object]]:
        with TestClient(app) as client:
            response = client.put(
                save_url,
                json={
                    "talent": {
                        "version": version,
                        "display_name": display_name,
                    }
                },
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                save_from_client,
                ["并发写入甲", "并发写入乙"],
            )
        )

    assert sorted(status for status, _ in responses) == [200, 409]
    conflict = next(payload for status, payload in responses if status == 409)
    assert conflict["error"]["code"] == "VERSION_CONFLICT"
    assert conflict["error"]["latest"]["version"] == version + 1

    with TestClient(app) as client:
        reloaded = client.get(card_url, params={"year": 2027})
    assert reloaded.status_code == 200
    assert reloaded.json()["talent"]["display_name"] in {"并发写入甲", "并发写入乙"}
    assert reloaded.json()["talent"]["version"] == version + 1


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


def test_development_action_syncs_back_to_dashboard_nomination_note(
    session_factory: sessionmaker[Session],
) -> None:
    context = seed_calibration_context(session_factory)
    position_id = context["first_position_id"]
    talent_id = context["talent_id"]
    save_url = (
        f"/api/v1/positions/{position_id}/talents/{talent_id}/calibration/2027"
    )

    with session_factory() as session:
        nomination = session.scalar(
            select(Nomination).where(
                Nomination.position_id == position_id,
                Nomination.talent_id == talent_id,
            )
        )
        assert nomination is not None
        nomination.nomination_note = "Legacy fictional development action"
        session.commit()

    with TestClient(app) as client:
        legacy_detail = client.get(detail_url(position_id, talent_id))
        saved = client.put(
            save_url,
            json={
                "version": 0,
                "development_action": "  Fictional shared development action  ",
            },
        )
        detail = client.get(detail_url(position_id, talent_id))
        dashboard = client.get(f"/api/v1/positions/{position_id}")
        cleared = client.put(
            save_url,
            json={
                "version": saved.json()["version"],
                "development_action": "   ",
            },
        )
        refreshed_dashboard = client.get(f"/api/v1/positions/{position_id}")

    assert legacy_detail.status_code == 200
    assert legacy_detail.json()["meeting_result"]["development_action"] == (
        "Legacy fictional development action"
    )
    assert saved.status_code == detail.status_code == dashboard.status_code == 200
    assert saved.json()["development_action"] == "Fictional shared development action"
    assert detail.json()["meeting_result"]["development_action"] == (
        "Fictional shared development action"
    )
    assert dashboard.json()["nominations"]["ready_now"][0]["nomination_note"] == (
        "Fictional shared development action"
    )
    assert cleared.status_code == 200
    assert cleared.json()["development_action"] is None
    assert (
        refreshed_dashboard.json()["nominations"]["ready_now"][0][
            "nomination_note"
        ]
        is None
    )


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
