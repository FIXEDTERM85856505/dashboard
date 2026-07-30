from io import BytesIO
from uuid import UUID, uuid4
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies.access import get_current_user
from app.core.domain_errors import DomainUnauthorized
from app.main import app
from app.models.audit_log import AuditLog
from app.models.data_transfer import ExportEvent
from app.models.enums import NominationSource, ReadinessLevel, UserRole
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.models.talent_assessment import TalentAssessment
from app.services.auth_service import AuthContext


def test_hr_admin_talent_crud_is_versioned_audited_and_delete_safe(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        legacy = Talent(display_name="虚构待补充标识人员")
        associated = Talent(
            employee_ref="ADMIN-ASSOCIATED-001",
            display_name="虚构关联人员",
        )
        position = Position(
            position_code="ADMIN/POSITION-001",
            division="ADMIN",
        )
        session.add_all([legacy, associated, position])
        session.flush()
        position.incumbent_talent_id = associated.id
        associated_id = associated.id
        session.commit()

    create_payload = {
        "employee_ref": " admin-talent-001 ",
        "display_name": " 虚构管理人员 ",
        "grade": " G8 ",
        "division": " ADMIN ",
        "function_name": " Engineering ",
        "location": " Test Location ",
        "performance": " ++ ",
        "tp_info": " TP2 ",
        "tp_year": 2027,
        "current_position_since": "2025-01-02",
        "retirement_countdown": " 10Y ",
        "tenure_count": " 2Y ",
        "is_unstable": False,
        "key_to_retain": True,
        "is_active": True,
    }
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/talents",
            json=create_payload,
            headers={"X-Request-ID": "talent-create-test"},
        )
        duplicate = client.post("/api/v1/talents", json=create_payload)
        listed = client.get(
            "/api/v1/talents",
            params={"q": "ADMIN-TALENT", "page": 1, "page_size": 10},
        )
        legacy_listed = client.get(
            "/api/v1/talents",
            params={"q": "待补充", "page": 1, "page_size": 10},
        )

        assert created.status_code == 201
        talent_id = created.json()["id"]
        assert created.json() == {
            "id": talent_id,
            "employee_ref": "ADMIN-TALENT-001",
            "display_name": "虚构管理人员",
            "grade": "G8",
            "division": "ADMIN",
            "function_name": "Engineering",
            "location": "Test Location",
            "performance": "++",
            "tp_info": "TP2",
            "tp_year": 2027,
            "current_position_since": "2025-01-02",
            "retirement_countdown": "10Y",
            "tenure_count": "2Y",
            "is_unstable": False,
            "key_to_retain": True,
            "is_active": True,
            "version": 1,
            "talent_card_available": False,
            "nominations": [],
        }
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "TALENT_EMPLOYEE_REF_EXISTS"
        assert listed.status_code == 200
        assert listed.json()["total"] == 1
        assert listed.json()["items"][0]["id"] == talent_id
        assert listed.json()["total_pages"] == 1
        assert legacy_listed.status_code == 200
        assert legacy_listed.json()["items"][0]["employee_ref"] is None

        immutable_ref = client.patch(
            f"/api/v1/talents/{talent_id}",
            json={"version": 1, "employee_ref": "CHANGED"},
        )
        updated = client.patch(
            f"/api/v1/talents/{talent_id}",
            json={
                "version": 1,
                "display_name": "虚构更新人员",
                "grade": None,
                "key_to_retain": False,
            },
            headers={"X-Request-ID": "talent-update-test"},
        )
        stale_update = client.patch(
            f"/api/v1/talents/{talent_id}",
            json={"version": 1, "location": "Stale"},
        )
        associated_delete = client.delete(
            f"/api/v1/talents/{associated_id}",
            headers={"If-Match": '"1"'},
        )
        stale_delete = client.delete(
            f"/api/v1/talents/{talent_id}",
            headers={"If-Match": '"1"'},
        )
        deleted = client.delete(
            f"/api/v1/talents/{talent_id}",
            headers={
                "If-Match": '"2"',
                "X-Request-ID": "talent-delete-test",
            },
        )

    assert immutable_ref.status_code == 422
    assert updated.status_code == 200
    assert updated.json()["employee_ref"] == "ADMIN-TALENT-001"
    assert updated.json()["display_name"] == "虚构更新人员"
    assert updated.json()["grade"] is None
    assert updated.json()["version"] == 2
    assert stale_update.status_code == 409
    assert stale_update.json()["error"]["code"] == "VERSION_CONFLICT"
    assert associated_delete.status_code == 409
    assert associated_delete.json()["error"]["code"] == "TALENT_IN_USE"
    assert stale_delete.status_code == 409
    assert stale_delete.json()["error"]["code"] == "VERSION_CONFLICT"
    assert deleted.status_code == 204

    with session_factory() as session:
        assert session.get(Talent, UUID(talent_id)) is None
        logs = list(
            session.scalars(
                select(AuditLog)
                .where(AuditLog.entity_id == UUID(talent_id))
                .order_by(AuditLog.created_at)
            ).all()
        )
        assert [log.action for log in logs] == ["CREATE", "UPDATE", "DELETE"]
        assert logs[1].changes["display_name"] == {"changed": True}
        assert "ADMIN-TALENT-001" not in str([log.changes for log in logs])
        assert "虚构更新人员" not in str([log.changes for log in logs])


def test_talent_admin_list_includes_saved_position_nominations(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        talent = Talent(
            employee_ref="ADMIN-NOMINATION-001",
            display_name="虚构提名人员",
        )
        position = Position(
            position_code="ADMIN/NOMINATION-001",
            position_name="虚构提名岗位",
            division="ADMIN",
        )
        session.add_all([talent, position])
        session.flush()
        position_id = position.id
        session.add(
            Nomination(
                position_id=position.id,
                talent_id=talent.id,
                readiness=ReadinessLevel.READY_2_3_YEARS,
                source_type=NominationSource.DROPDOWN,
                nomination_note="虚构提名备注",
                created_by="test-user",
                updated_by="test-user",
            )
        )
        session.commit()

    with TestClient(app) as client:
        response = client.get(
            "/api/v1/talents",
            params={"q": "ADMIN-NOMINATION-001", "page": 1, "page_size": 10},
        )

    assert response.status_code == 200
    assert response.json()["items"][0]["talent_card_available"] is True
    assert response.json()["items"][0]["nominations"] == [
        {
            "position_id": str(position_id),
            "position_code": "ADMIN/NOMINATION-001",
            "position_name": "虚构提名岗位",
            "readiness": "READY_2_3_YEARS",
            "nomination_note": "虚构提名备注",
        }
    ]


def test_talent_admin_endpoints_reject_non_hr_roles_and_unauthenticated(
    session_factory: sessionmaker[Session],
) -> None:
    del session_factory
    endpoints = (
        ("GET", "/api/v1/talents", {}),
        (
            "POST",
            "/api/v1/talents",
            {"json": {"employee_ref": "DENIED-001", "display_name": "虚构拒绝"}},
        ),
        (
            "PATCH",
            f"/api/v1/talents/{uuid4()}",
            {"json": {"version": 1, "display_name": "虚构拒绝"}},
        ),
        (
            "DELETE",
            f"/api/v1/talents/{uuid4()}",
            {"headers": {"If-Match": '"1"'}},
        ),
        ("GET", "/api/v1/export/position-incumbent/excel", {}),
        ("GET", "/api/v1/export/meeting-dashboard/excel", {}),
        (
            "POST",
            "/api/v1/export/talent-cards/pdf",
            {"json": {"talent_ids": [str(uuid4())], "year": 2027}},
        ),
    )

    try:
        for role in (
            UserRole.VIEWER,
            UserRole.CALIBRATION_EDITOR,
            UserRole.SYSTEM_ADMIN,
        ):
            app.dependency_overrides[get_current_user] = lambda role=role: AuthContext(
                user_id=uuid4(),
                subject=f"test-{role.value}",
                display_name="虚构无权限用户",
                email=None,
                roles=frozenset({role}),
                position_ids=frozenset(),
            )
            with TestClient(app) as client:
                for method, url, kwargs in endpoints:
                    response = client.request(method, url, **kwargs)
                    assert response.status_code == 403
                    assert response.json()["error"]["code"] == "HR_ADMIN_REQUIRED"

        def unauthenticated() -> AuthContext:
            raise DomainUnauthorized()

        app.dependency_overrides[get_current_user] = unauthenticated
        with TestClient(app) as client:
            response = client.get("/api/v1/talents")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_selected_talent_cards_export_as_individual_pdfs(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        incumbent = Talent(
            employee_ref="PDF-INCUMBENT-001",
            display_name="虚构 PDF 在职人员",
            division="PDF",
            function_name="Engineering",
            location="Test Location",
        )
        successor = Talent(
            employee_ref="PDF-SUCCESSOR-001",
            display_name="虚构 PDF 提名人员",
            division="PDF",
            function_name="Engineering",
            location="Test Location",
        )
        incumbent_position = Position(
            position_code="PDF-POSITION-001",
            position_name="虚构 PDF 在职岗位",
            division="PDF",
        )
        successor_position = Position(
            position_code="PDF-POSITION-002",
            position_name="虚构 PDF 提名岗位",
            division="PDF",
        )
        session.add_all([
            incumbent, successor, incumbent_position, successor_position,
        ])
        session.flush()
        incumbent_position.incumbent_talent_id = incumbent.id
        session.add(
            Nomination(
                position_id=successor_position.id,
                talent_id=successor.id,
                readiness=ReadinessLevel.READY_NOW,
                source_type=NominationSource.DROPDOWN,
                created_by="test-user",
                updated_by="test-user",
            )
        )
        incumbent_id = incumbent.id
        successor_id = successor.id
        session.commit()

    with TestClient(app) as client:
        exported = client.post(
            "/api/v1/export/talent-cards/pdf",
            json={
                "talent_ids": [str(incumbent_id), str(successor_id)],
                "year": 2027,
            },
            headers={"X-Request-ID": "talent-card-pdf-export-test"},
        )

    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("application/zip")
    assert exported.headers["x-export-row-count"] == "2"
    with ZipFile(BytesIO(exported.content)) as archive:
        names = archive.namelist()
        assert names == [
            "001-PDF-POSITION-001-talent-card.pdf",
            "002-PDF-POSITION-002-talent-card.pdf",
        ]
        assert all(archive.read(name).startswith(b"%PDF-") for name in names)

    with session_factory() as session:
        event = session.scalar(
            select(ExportEvent).where(
                ExportEvent.id == UUID(exported.headers["x-export-event-id"])
            )
        )
        assert event is not None
        assert event.filter_params == {
            "format": "talent_card_pdf_zip",
            "year": 2027,
        }
        assert event.row_count == 2


def test_position_incumbent_export_is_safe_audited_and_reimportable(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        talent = Talent(
            employee_ref="EXPORT-INCUMBENT-001",
            display_name="虚构导出人员",
            grade="G9",
            division="EXPORT",
            function_name="Engineering",
            location="Test Location",
            performance="++",
            tp_info="TP2",
            tp_year=2027,
            retirement_countdown="12Y",
            tenure_count="3Y",
            is_unstable=False,
            key_to_retain=True,
        )
        position = Position(
            position_code="EXPORT/POSITION-001",
            position_name="虚构导出岗位",
            position_level="L3",
            division="EXPORT",
            function_name="Engineering",
            location="Test Location",
            vacancy_triggers="=FORMULA()",
        )
        session.add_all([talent, position])
        session.flush()
        position.incumbent_talent_id = talent.id
        session.add(
            TalentAssessment(
                talent_id=talent.id,
                cross_division=True,
                cross_function=False,
                international_experience=True,
                leadership_experience=True,
                project_experience=False,
                movement_notes="虚构跨区域经历",
            )
        )
        session.commit()

    with TestClient(app) as client:
        exported = client.get(
            "/api/v1/export/position-incumbent/excel",
            headers={"X-Request-ID": "position-incumbent-export-test"},
        )

    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert exported.headers["x-export-row-count"] == "2"
    workbook = load_workbook(BytesIO(exported.content), data_only=False)
    assert workbook.sheetnames == ["position overview", "position detail"]
    overview = workbook["position overview"]
    detail = workbook["position detail"]
    overview_values = {
        overview.cell(1, column).value: overview.cell(2, column).value
        for column in range(1, overview.max_column + 1)
    }
    detail_values = {
        detail.cell(1, column).value: detail.cell(2, column).value
        for column in range(1, detail.max_column + 1)
    }
    assert overview_values["position_code"] == "EXPORT/POSITION-001"
    assert overview_values["position_level"] == "L3"
    assert overview_values["vacancy_triggers"] == "'=FORMULA()"
    assert detail_values["talent_employee_ref"] == "EXPORT-INCUMBENT-001"
    assert detail_values["talent_function"] == "Engineering"
    assert detail_values["key_to_retain"] == "Y"
    assert detail_values["is_active"] == "Y"
    assert detail_values["version"] == 1
    assert detail_values["cross_division"] == "Y"
    assert detail_values["cross_function"] == "N"
    assert "Date of Birth" not in detail_values
    assert "Gender" not in detail_values
    workbook.close()

    with TestClient(app) as client:
        preview = client.post(
            "/api/v1/import/excel/preview",
            files={
                "file": (
                    "position-incumbent-export.xlsx",
                    exported.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        preview_payload = preview.json()
        committed = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": preview_payload["preview_token"],
                "file_sha256": preview_payload["file_sha256"],
            },
        )

    assert preview.status_code == 200
    assert preview_payload["error_count"] == 0
    assert preview_payload["conflict_count"] == 0
    normalized_talent = next(
        row["normalized"]
        for row in preview_payload["rows"]
        if row["entity_type"] == "TALENT"
    )
    assert normalized_talent["function_name"] == "Engineering"
    assert normalized_talent["key_to_retain"] is True
    assert committed.status_code == 200
    assert committed.json()["status"] == "COMMITTED"

    with session_factory() as session:
        event = session.scalar(
            select(ExportEvent).where(
                ExportEvent.id == UUID(exported.headers["x-export-event-id"])
            )
        )
        assert event is not None
        assert event.filter_params == {"workbook": "position_incumbent"}
        audit = session.scalar(
            select(AuditLog).where(
                AuditLog.entity_type == "EXPORT_EVENT",
                AuditLog.entity_id == event.id,
            )
        )
        assert audit is not None
        assert audit.action == "EXPORT"
