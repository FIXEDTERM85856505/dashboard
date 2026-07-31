from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.main import app
from app.models.calibration_readiness_tracking import CalibrationReadinessTracking
from app.models.calibration_result import CalibrationResult
from app.models.data_transfer import ExportEvent, ImportBatch, ImportRowSource
from app.models.audit_log import AuditLog
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.models.talent_assessment import TalentAssessment


OVERVIEW_HEADERS = [
    "position_code",
    "position_name",
    "position_level",
    "division",
    "function_name",
    "location",
    "vacancy_risk",
    "vacancy_triggers",
    "incumbent_employee_ref",
    "incumbent_name",
]
DETAIL_HEADERS = [
    "position_code",
    "talent_employee_ref",
    "talent_name",
    "talent_division",
    "talent_function",
    "talent_location",
    "current_position_since",
    "readiness",
    "cross_gb",
    "nomination_note",
    "source_type",
    "manual_input",
]


def workbook_bytes(
    overview_rows: list[list[object]],
    detail_rows: list[list[object]],
    *,
    include_detail: bool = True,
) -> bytes:
    workbook = Workbook()
    overview = workbook.active
    overview.title = "position overview"
    overview.append(OVERVIEW_HEADERS)
    for row in overview_rows:
        # Existing fixtures use the legacy template. Keep them valid while each
        # explicit Position level test uses the new column.
        normalized_row = (
            [*row[:2], None, *row[2:]]
            if len(row) < len(OVERVIEW_HEADERS)
            else row
        )
        overview.append(normalized_row)
    if include_detail:
        detail = workbook.create_sheet("position detail")
        detail.append(DETAIL_HEADERS)
        for row in detail_rows:
            detail.append(row)
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def source_workbook_bytes(
    *,
    age_header: str = "Age",
    performance_check: str = "Y",
    tenure_check: str = "Y",
    retirement_check: str = "N",
    career_element_check: str = "Y",
    tp_info: object = "TP2",
    successor_cross_function: object = "N",
    org_unit: object = "TEST/UNIT",
    position_since: object = date(2025, 1, 2),
    career_elements_note: object = "Fictional career note",
) -> bytes:
    blue = PatternFill(fill_type="solid", fgColor="0070C0")
    gray = PatternFill(fill_type="solid", fgColor="D9E1F2")
    workbook = Workbook()

    positions = workbook.active
    positions.title = "pOsItIoN pOoL"
    positions.append([None, None, "Data for Dashboard"])
    positions.append([
        "Division", "Function", "Position", "Grade", "Location",
        "Incumbent", "Flag Position", "Vacancy Triggers",
    ])
    for cell in positions[2][:7]:
        cell.fill = blue
    positions[2][7].fill = gray
    positions.append([
        "TEST", "Engineering", "Fictional Source Role", "L4",
        "Test City", "Fictional Successor", "Y", "=1+1",
    ])

    successors = workbook.create_sheet("sUcCeSsOr PoOl")
    successor_headers = [
        "No.", "Local ID", "Name", "Performance Check", "Tenure Check",
        "Retirement Check", "TP info", "TP2 Career Element Check",
        "Org. Unit", "Division", "Function", "Working Location", age_header, "Salary Grade", "Position Since",
        "Cross-division", "Cross-function", "International", "Project",
        "Leadership", "Career Elements Note",
        "Comments - Competency & Leadership",
        "Comments - Potential & Willingness", "Working History",
        "Position Nomination", "Recommand for", "Performance",
    ]
    successors.append(successor_headers)
    for cell in successors[1][:-1]:
        cell.fill = blue
    successors[1][-1].fill = gray
    successors.append([
        "S1", "FICTIONAL-001", "Fictional Successor", performance_check, tenure_check, retirement_check,
        tp_info, career_element_check, org_unit, "TEST", "Engineering", "Example City", "42", "L3",
        position_since, "Y", successor_cross_function, "Y", "N", "Y",
        career_elements_note, "Fictional competency",
        "Fictional potential", "Fictional working history",
        "2027 ready for Fictional Source Role", "2-3 yrs ready", "=1+1",
    ])

    overview = workbook.create_sheet("SPL Overview")
    overview.append([])
    overview.append(["Position", None, None, None, None, None, "ready-now", None, "2-3 yrs ready", None, "3+ yrs ready"])
    overview.append([None, None, None, None, None, None, 2026, 2027, 2028, 2029, 2030, 2031, 2032])
    for cell in overview[2]:
        if cell.value is not None:
            cell.fill = blue
    for cell in overview[3][6:13]:
        cell.fill = blue
    overview.append(["Fictional Source Role", None, None, None, None, None, "S1. Fictional Successor"])

    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def valid_workbook() -> bytes:
    return workbook_bytes(
        [
            [
                " import/position-001 ",
                "“示例导入岗位”",
                "L5",
                "IMPORT",
                "Engineering",
                "Test Location",
                "y",
                None,
                None,
                None,
            ]
        ],
        [
            [
                "IMPORT/POSITION-001",
                " import-talent-001 ",
                "示例导入人才",
                "IMPORT",
                "Engineering",
                "Test Location",
                date(2025, 1, 2),
                "Ready 2–3 years",
                "Y",
                "示例提名原因",
                "dropdown",
                None,
            ]
        ],
    )


def preview(client: TestClient, content: bytes, filename: str = "sample.xlsx"):
    return client.post(
        "/api/v1/import/excel/preview",
        files={
            "file": (
                filename,
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )


def test_preview_commit_idempotency_and_filtered_export(
    session_factory: sessionmaker[Session],
) -> None:
    content = valid_workbook()
    with TestClient(app) as client:
        preview_response = preview(client, content)

        assert preview_response.status_code == 200
        preview_payload = preview_response.json()
        assert preview_payload["add_count"] == 3
        assert preview_payload["update_count"] == 0
        assert preview_payload["conflict_count"] == 0
        assert preview_payload["error_count"] == 0
        normalized_position = next(
            row["normalized"]
            for row in preview_payload["rows"]
            if row["entity_type"] == "POSITION"
        )
        normalized_talent = next(
            row["normalized"]
            for row in preview_payload["rows"]
            if row["entity_type"] == "TALENT"
        )
        assert normalized_position["position_code"] == "IMPORT/POSITION-001"
        assert normalized_position["position_name"] == '"示例导入岗位"'
        assert normalized_position["position_level"] == "L5"
        assert normalized_position["vacancy_risk"] is True
        assert normalized_talent["current_position_since"] == "2025-01-02"

        wrong_hash = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": preview_payload["preview_token"],
                "file_sha256": "0" * 64,
            },
        )
        assert wrong_hash.status_code == 409
        assert wrong_hash.json()["error"]["code"] == "IMPORT_FILE_HASH_MISMATCH"

        commit_body = {
            "preview_token": preview_payload["preview_token"],
            "file_sha256": preview_payload["file_sha256"],
        }
        committed = client.post("/api/v1/import/excel/commit", json=commit_body)
        committed_again = client.post("/api/v1/import/excel/commit", json=commit_body)
        exported = client.get("/api/v1/export/excel", params={"division": "IMPORT"})

    assert committed.status_code == 200
    assert committed.json()["status"] == "COMMITTED"
    assert committed.json()["row_count"] == 3
    assert committed_again.status_code == 200
    assert committed_again.json() == committed.json()
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert exported.headers["x-export-row-count"] == "2"

    exported_book = load_workbook(BytesIO(exported.content), data_only=False)
    assert exported_book.sheetnames == ["position overview", "position detail"]
    overview = exported_book["position overview"]
    assert [cell.value for cell in overview[1]] == [
        "Division",
        "Function",
        "Position",
        "Position level",
        "Location",
        "Incumbent",
        "Risk position",
        "Ready-now",
        "2–3 years",
        "3 years+",
    ]
    assert overview["A2"].value == "IMPORT"
    assert overview["C2"].value == 'IMPORT/POSITION-001 · "示例导入岗位"'
    assert overview["D2"].value == "L5"
    assert overview["G2"].value == "Risk"
    assert overview["I2"].value == "示例导入人才"
    assert exported_book["position detail"]["B2"].value == "IMPORT-TALENT-001"
    exported_book.close()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Position)) == 1
        assert session.scalar(select(func.count()).select_from(Talent)) == 1
        assert session.scalar(select(func.count()).select_from(Nomination)) == 1
        assert session.scalar(select(func.count()).select_from(ImportRowSource)) == 3
        assert session.scalar(select(func.count()).select_from(ExportEvent)) == 1
        batch = session.get(ImportBatch, committed.json()["batch_id"])
        assert batch is not None
        assert batch.preview_payload["rows"] == []


def test_dashboard_export_uses_requested_business_columns(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        incumbent = Talent(
            employee_ref="EXPORT-INCUMBENT-001",
            display_name="Fictional Incumbent",
        )
        ready_now = Talent(
            employee_ref="EXPORT-READY-001",
            display_name="Fictional Ready Candidate",
        )
        ready_later = Talent(
            employee_ref="EXPORT-LATER-001",
            display_name="Fictional Later Candidate",
        )
        position = Position(
            position_code="EXPORT/REPORT-001",
            position_name="Fictional Role",
            position_level="L4",
            division="EXPORT",
            function_name="Engineering",
            location="Test Location",
            vacancy_risk=True,
        )
        session.add_all([incumbent, ready_now, ready_later, position])
        session.flush()
        position.incumbent_talent_id = incumbent.id
        session.add_all(
            [
                Nomination(
                    position_id=position.id,
                    talent_id=ready_now.id,
                    readiness=ReadinessLevel.READY_NOW,
                    source_type=NominationSource.DROPDOWN,
                    created_by="test-user",
                    updated_by="test-user",
                ),
                Nomination(
                    position_id=position.id,
                    talent_id=ready_later.id,
                    readiness=ReadinessLevel.READY_2_3_YEARS,
                    source_type=NominationSource.DROPDOWN,
                    created_by="test-user",
                    updated_by="test-user",
                ),
                Nomination(
                    position_id=position.id,
                    readiness=ReadinessLevel.READY_3_PLUS_YEARS,
                    source_type=NominationSource.MANUAL,
                    manual_input="Fictional Future Candidate",
                    created_by="test-user",
                    updated_by="test-user",
                ),
            ]
        )
        session.commit()

    with TestClient(app) as client:
        exported = client.get("/api/v1/export/excel", params={"division": "EXPORT"})

    assert exported.status_code == 200
    workbook = load_workbook(BytesIO(exported.content), data_only=False)
    overview = workbook["position overview"]
    assert [cell.value for cell in overview[1]] == [
        "Division",
        "Function",
        "Position",
        "Position level",
        "Location",
        "Incumbent",
        "Risk position",
        "Ready-now",
        "2–3 years",
        "3 years+",
    ]
    assert [overview.cell(2, column).value for column in range(1, 11)] == [
        "EXPORT",
        "Engineering",
        "EXPORT/REPORT-001 · Fictional Role",
        "L4",
        "Test Location",
        "Fictional Incumbent",
        "Risk",
        "Fictional Ready Candidate",
        "Fictional Later Candidate",
        "Fictional Future Candidate",
    ]
    workbook.close()


def test_meeting_dashboard_export_uses_latest_persisted_fields(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        incumbent = Talent(
            employee_ref="FICTIONAL-INCUMBENT-900",
            display_name="Fictional Incumbent",
        )
        talent = Talent(
            employee_ref="FICTIONAL-MEETING-001",
            successor_no="S900",
            display_name="Fictional Meeting Candidate",
            age="42",
            org_unit="TEST/UNIT",
            grade="L3",
            division="TEST",
            function_name="Engineering",
            location="Test City",
            current_position_since=date(2025, 1, 2),
            working_history="Fictional working history",
            performance_check=True,
            tenure_check=False,
            retirement_check=True,
            tp_info="TP2",
            career_element_check=True,
        )
        position = Position(
            position_code="MEETING/POS-001",
            position_name="Fictional Meeting Role",
            position_level="L4",
            division="TEST",
            function_name="Engineering",
            location="Test City",
            vacancy_risk=True,
        )
        legacy_tracking_parent = Position(
            position_code="MEETING/LEGACY-TRACKING-PARENT",
            position_name="Inactive legacy tracking parent",
            division="TEST",
            is_active=False,
        )
        session.add_all([incumbent, talent, position, legacy_tracking_parent])
        session.flush()
        position.incumbent_talent_id = incumbent.id
        assessment = TalentAssessment(
            talent_id=talent.id,
            competency_leadership="Fictional competency",
            potential_willingness="Fictional potential",
            movement_notes="Fictional career note",
            cross_division=True,
            cross_function=False,
            international_experience=True,
            project_experience=False,
            leadership_experience=True,
        )
        nomination = Nomination(
            position_id=position.id,
            talent_id=talent.id,
            readiness=ReadinessLevel.READY_2_3_YEARS,
            source_type=NominationSource.DROPDOWN,
            cross_gb=False,
            cross_function=False,
            created_by="test-user",
            updated_by="test-user",
        )
        session.add_all([assessment, nomination])
        session.flush()
        result = CalibrationResult(
            # Older Talent Card saves could attach a nomination's tracking row
            # to the card's position result instead of the nomination position.
            position_id=legacy_tracking_parent.id,
            talent_id=talent.id,
            calibration_year=2027,
            meeting_status="SUBMITTED",
        )
        session.add(result)
        session.flush()
        session.add(
            CalibrationReadinessTracking(
                calibration_result_id=result.id,
                nomination_id=nomination.id,
                readiness=ReadinessLevel.READY_2_3_YEARS,
                next_step_development="Fictional next step",
                cross_gb=True,
                cross_function=True,
                position_mapping="Fictional mapped role",
                movement_year="2029",
                follow_up_action="Fictional follow up",
                responsible="Fictional Owner",
                tracking_time="Quarterly",
            )
        )
        session.commit()

    with TestClient(app) as client:
        exported = client.get(
            "/api/v1/export/meeting-dashboard/excel",
            headers={"X-Request-ID": "meeting-dashboard-export-test"},
        )

    assert exported.status_code == 200
    assert exported.headers["x-export-row-count"] == "2"
    workbook = load_workbook(BytesIO(exported.content), data_only=False)
    assert workbook.sheetnames == ["Export-Position", "Export-Talent"]
    position_sheet = workbook["Export-Position"]
    talent_sheet = workbook["Export-Talent"]
    assert [cell.value for cell in position_sheet[1]] == [
        "Position Org Unit",
        "Division",
        "Function",
        "Position Level",
        "Location",
        "Incumbent",
        "Flag Position",
        "Ready-now Successor Name",
        "2-3yrs ready Successor Name",
        "3yrs+ ready Successor Name",
    ]
    assert [cell.value for cell in talent_sheet[1]] == [
        "No.", "Name", "Local ID", "Age", "Org Unit", "Salary Grade",
        "Working Location", "Position Since", "Working History",
        "SPL Comment-Competency & Leadership",
        "SPL Comment-Potential & Willingness", "Career Elment Notes",
        "Cross-division", "Cross-function", "International", "Project",
        "Leadership", "Performance Check", "Tenure Check",
        "Retirement Check", "TP info", "TP2 Career Element Check",
        "Readiness Level", "Successor for Position",
        "Next Step Development", "Cross-GB", "Cross-function",
        "Position Mapping", "Year of Movement(plan)", "Follow Up Action",
        "Responsible", "Tracking Time",
    ]
    assert [position_sheet.cell(2, column).value for column in range(1, 11)] == [
        "MEETING/POS-001",
        "TEST",
        "Engineering",
        "L4",
        "Test City",
        "Fictional Incumbent",
        "Y",
        None,
        "Fictional Meeting Candidate",
        None,
    ]
    assert [talent_sheet.cell(2, column).value for column in range(1, 33)] == [
        "S900",
        "Fictional Meeting Candidate",
        "FICTIONAL-MEETING-001",
        "42",
        "TEST/UNIT",
        "L3",
        "Test City",
        datetime(2025, 1, 2),
        "Fictional working history",
        "Fictional competency",
        "Fictional potential",
        "Fictional career note",
        "Y", "N", "Y", "N", "Y",
        "Meet", "Not Meet", "Meet", "TP2", "Meet",
        "2–3 yrs ready",
        "MEETING/POS-001",
        "Fictional next step",
        "Y", "Y",
        "Fictional mapped role",
        "2029",
        "Fictional follow up",
        "Fictional Owner",
        "Quarterly",
    ]
    assert position_sheet.freeze_panes == "A2"
    assert talent_sheet.freeze_panes == "A2"
    workbook.close()

    with session_factory() as session:
        event = session.get(
            ExportEvent,
            exported.headers["x-export-event-id"],
        )
        assert event is not None
        assert event.filter_params == {
            "workbook": "meeting_dashboard",
            "sheets": ["Export-Position", "Export-Talent"],
        }
        assert event.row_count == 2
        audit = session.scalar(
            select(AuditLog).where(
                AuditLog.request_id == "meeting-dashboard-export-test"
            )
        )
        assert audit is not None
        assert audit.action == "EXPORT"


def test_preview_reports_missing_sheet_formula_and_name_only_conflict(
    session_factory: sessionmaker[Session],
) -> None:
    del session_factory
    missing_sheet = workbook_bytes(
        [["IMPORT/MISSING-DETAIL", "Missing", "IMPORT"]],
        [],
        include_detail=False,
    )
    formula_workbook = workbook_bytes(
        [["IMPORT/FORMULA", "=1+1", "IMPORT"]],
        [],
    )
    name_only = workbook_bytes(
        [["IMPORT/NAME-ONLY", "Name only", "IMPORT"]],
        [
            [
                "IMPORT/NAME-ONLY",
                None,
                "示例同名人才",
                None,
                None,
                None,
                None,
                "READY_NOW",
                "N",
                None,
                "DROPDOWN",
                None,
            ]
        ],
    )

    with TestClient(app) as client:
        missing_response = preview(client, missing_sheet)
        formula_response = preview(client, formula_workbook)
        conflict_response = preview(client, name_only)
        conflict_payload = conflict_response.json()
        blocked_commit = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": conflict_payload["preview_token"],
                "file_sha256": conflict_payload["file_sha256"],
            },
        )

    assert missing_response.status_code == 200
    assert missing_response.json()["error_count"] >= 1
    assert any(
        row["code"] == "EXCEL_SHEET_MISSING"
        for row in missing_response.json()["rows"]
    )
    assert formula_response.status_code == 200
    assert any(
        row["code"] == "EXCEL_FORMULA_FORBIDDEN"
        for row in formula_response.json()["rows"]
    )
    assert conflict_response.status_code == 200
    assert conflict_payload["conflict_count"] == 1
    assert blocked_commit.status_code == 409
    assert blocked_commit.json()["error"]["code"] == "IMPORT_PREVIEW_HAS_ISSUES"


def test_preview_rejects_wrong_type_oversize_and_macro(
    session_factory: sessionmaker[Session],
) -> None:
    del session_factory
    content = valid_workbook()
    macro_buffer = BytesIO(content)
    with ZipFile(macro_buffer, "a") as archive:
        archive.writestr("xl/vbaProject.bin", b"not-a-real-macro")
    macro_content = macro_buffer.getvalue()
    external_buffer = BytesIO(content)
    with ZipFile(external_buffer, "a") as archive:
        archive.writestr("xl/externalLinks/externalLink1.xml", b"<externalLink />")
    external_content = external_buffer.getvalue()

    with TestClient(app) as client:
        wrong_type = preview(client, content, "sample.xlsm")
        macro = preview(client, macro_content)
        external = preview(client, external_content)

    assert wrong_type.status_code == 422
    assert wrong_type.json()["error"]["code"] == "EXCEL_FILE_TYPE_INVALID"
    assert macro.status_code == 422
    assert macro.json()["error"]["code"] == "EXCEL_MACRO_FORBIDDEN"
    assert external.status_code == 422
    assert external.json()["error"]["code"] == "EXCEL_EXTERNAL_LINK_FORBIDDEN"

    app.dependency_overrides[get_settings] = lambda: Settings(
        excel_max_file_bytes=10
    )
    try:
        with TestClient(app) as client:
            oversize = preview(client, content)
    finally:
        app.dependency_overrides.clear()
    assert oversize.status_code == 422
    assert oversize.json()["error"]["code"] == "EXCEL_FILE_TOO_LARGE"


def test_boolean_date_row_cell_limits_and_export_formula_safety(
    session_factory: sessionmaker[Session],
) -> None:
    mixed_booleans = workbook_bytes(
        [
            ["IMPORT/BOOL-YES", "Yes", "IMPORT", None, None, "Y"],
            ["IMPORT/BOOL-NO", "No", "IMPORT", None, None, "n"],
        ],
        [],
    )
    invalid_date = workbook_bytes(
        [["IMPORT/BAD-DATE", "Bad date", "IMPORT"]],
        [
            [
                "IMPORT/BAD-DATE",
                "IMPORT-BAD-DATE-TALENT",
                "示例日期人才",
                None,
                None,
                None,
                "not-a-date",
                "READY_NOW",
                "N",
                None,
                "DROPDOWN",
                None,
            ]
        ],
    )
    with TestClient(app) as client:
        boolean_response = preview(client, mixed_booleans)
        date_response = preview(client, invalid_date)

    assert boolean_response.status_code == 200
    vacancy_values = [
        row["normalized"]["vacancy_risk"]
        for row in boolean_response.json()["rows"]
        if row["entity_type"] == "POSITION"
    ]
    assert vacancy_values == [True, False]
    assert date_response.status_code == 200
    assert any(
        row["code"] == "DETAIL_VALUE_INVALID"
        for row in date_response.json()["rows"]
    )

    app.dependency_overrides[get_settings] = lambda: Settings(excel_max_rows=1)
    try:
        with TestClient(app) as client:
            row_limit = preview(client, mixed_booleans)
    finally:
        app.dependency_overrides.clear()
    assert row_limit.status_code == 422
    assert row_limit.json()["error"]["code"] == "EXCEL_ROW_LIMIT_EXCEEDED"

    app.dependency_overrides[get_settings] = lambda: Settings(excel_max_cell_length=5)
    try:
        with TestClient(app) as client:
            cell_limit = preview(client, mixed_booleans)
    finally:
        app.dependency_overrides.clear()
    assert cell_limit.status_code == 200
    assert any(
        row["code"] == "EXCEL_CELL_TOO_LONG"
        for row in cell_limit.json()["rows"]
    )

    with session_factory() as session:
        session.add(
            Position(
                position_code="IMPORT/FORMULA-SAFE",
                position_name="=HYPERLINK(\"https://invalid.example\")",
                division="FORMULA-SAFE",
            )
        )
        session.commit()
    with TestClient(app) as client:
        exported = client.get(
            "/api/v1/export/excel", params={"division": "FORMULA-SAFE"}
        )
    workbook = load_workbook(BytesIO(exported.content), data_only=False)
    exported_position = workbook["position overview"]["C2"]
    assert "'=HYPERLINK" in exported_position.value
    assert exported_position.data_type == "s"
    workbook.close()


def test_expired_preview_and_stale_commit_roll_back_every_change(
    session_factory: sessionmaker[Session],
) -> None:
    expiring_content = valid_workbook()
    stale_content = workbook_bytes(
        [
            ["IMPORT/STALE-001", "First", "IMPORT"],
            ["IMPORT/STALE-002", "Second", "IMPORT"],
        ],
        [],
    )
    with TestClient(app) as client:
        expiring_preview = preview(client, expiring_content).json()
        stale_preview = preview(client, stale_content).json()

    with session_factory() as session:
        expiring_batch = session.get(ImportBatch, expiring_preview["batch_id"])
        assert expiring_batch is not None
        expiring_batch.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        session.add(Position(position_code="IMPORT/STALE-002", division="IMPORT"))
        session.commit()

    with TestClient(app) as client:
        expired = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": expiring_preview["preview_token"],
                "file_sha256": expiring_preview["file_sha256"],
            },
        )
        stale = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": stale_preview["preview_token"],
                "file_sha256": stale_preview["file_sha256"],
            },
        )

    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "IMPORT_PREVIEW_EXPIRED"
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "IMPORT_PREVIEW_STALE"
    with session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(Position).where(
                Position.position_code == "IMPORT/STALE-001"
            )
        ) == 0
        assert session.scalar(
            select(func.count()).select_from(Position).where(
                Position.position_code == "IMPORT/STALE-002"
            )
        ) == 1
        assert session.scalar(select(func.count()).select_from(AuditLog)) == 0


def test_data_transfer_endpoints_are_blocked_outside_development(
    session_factory: sessionmaker[Session],
) -> None:
    del session_factory
    app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="production",
        allow_development_auth=False,
        oidc_issuer="https://login.example.test",
        oidc_audience="spl-dashboard",
        oidc_jwks_url="https://login.example.test/jwks",
    )
    try:
        with TestClient(app) as client:
            preview_response = preview(client, valid_workbook())
            export_response = client.get("/api/v1/export/excel")
    finally:
        app.dependency_overrides.clear()

    assert preview_response.status_code == 401
    assert preview_response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert export_response.status_code == 401


def test_position_successor_workbook_imports_only_blue_fields(
    session_factory: sessionmaker[Session],
) -> None:
    content = source_workbook_bytes()
    with TestClient(app) as client:
        preview_response = preview(client, content, "position-successor.xlsx")
        assert preview_response.status_code == 200
        preview_payload = preview_response.json()
        assert preview_payload["add_count"] == 3
        assert preview_payload["update_count"] == 0
        assert preview_payload["conflict_count"] == 0
        assert preview_payload["error_count"] == 0
        committed = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": preview_payload["preview_token"],
                "file_sha256": preview_payload["file_sha256"],
            },
        )

    assert committed.status_code == 200
    assert committed.json()["row_count"] == 3
    with session_factory() as session:
        position = session.scalar(
            select(Position).where(Position.position_name == "Fictional Source Role")
        )
        talent = session.scalar(
            select(Talent).where(Talent.employee_ref == "FICTIONAL-001")
        )
        assert position is not None
        assert talent is not None
        assert position.position_level == "L4"
        assert position.vacancy_risk is True
        assert position.incumbent_talent_id == talent.id
        assert position.vacancy_triggers is None
        assert talent.successor_no == "S1"
        assert talent.org_unit == "TEST/UNIT"
        assert talent.grade == "L3"
        assert talent.location == "Example City"
        assert talent.age == "42"
        assert talent.performance_check is True
        assert talent.tenure_check is True
        assert talent.retirement_check is False
        assert talent.career_element_check is True
        assert talent.working_history == "Fictional working history"
        assert (
            talent.position_nomination
            == "2027 ready for Fictional Source Role"
        )
        assert (
            talent.readiness_recommendation
            == ReadinessLevel.READY_2_3_YEARS.value
        )
        assert talent.performance is None
        assessment = session.get(TalentAssessment, talent.id)
        assert assessment is not None
        assert assessment.competency_leadership == "Fictional competency"
        nomination = session.scalar(
            select(Nomination).where(
                Nomination.position_id == position.id,
                Nomination.talent_id == talent.id,
            )
        )
        assert nomination is not None
        assert nomination.readiness == ReadinessLevel.READY_NOW
        assert nomination.cross_gb is True
        assert nomination.cross_function is False
        assert nomination.position_mapping == "Fictional Source Role"
        assert nomination.movement_year == "2026"
        talent_audit = session.scalar(
            select(AuditLog).where(
                AuditLog.entity_type == "TALENT",
                AuditLog.entity_id == talent.id,
            )
        )
        assert talent_audit is not None
        assert talent_audit.changes["position_nomination"] == {"changed": True}
        assert talent_audit.changes["readiness_recommendation"] == {"changed": True}
        sources = set(
            session.scalars(
                select(ImportRowSource.sheet_name).where(
                    ImportRowSource.batch_id == committed.json()["batch_id"]
                )
            ).all()
        )
        assert sources == {"Position Pool", "Successor Pool", "SPL Overview"}


def test_source_workbook_accepts_check_labels_and_birthday_age(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        session.add(
            Talent(
                employee_ref="FICTIONAL-001",
                display_name="Fictional Successor",
                org_unit="STALE/UNIT",
                current_position_since=date(2020, 1, 1),
                retirement_check=True,
            )
        )
        session.flush()
        talent = session.scalar(
            select(Talent).where(Talent.employee_ref == "FICTIONAL-001")
        )
        assert talent is not None
        session.add(
            TalentAssessment(
                talent_id=talent.id,
                cross_function=True,
                movement_notes="Stale career note",
            )
        )
        session.commit()

    content = source_workbook_bytes(
        age_header="Birthday",
        performance_check="Meet",
        tenure_check="Not Meet",
        retirement_check="N/A",
        career_element_check="Meet",
        successor_cross_function=None,
        org_unit=None,
        position_since=None,
        career_elements_note=None,
    )
    with TestClient(app) as client:
        preview_payload = preview(client, content, "position-successor.xlsx").json()
        assert preview_payload["conflict_count"] == 0
        assert preview_payload["error_count"] == 0
        committed = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": preview_payload["preview_token"],
                "file_sha256": preview_payload["file_sha256"],
            },
        )

    assert committed.status_code == 200
    with session_factory() as session:
        talent = session.scalar(
            select(Talent).where(Talent.employee_ref == "FICTIONAL-001")
        )
        assert talent is not None
        assert talent.age == "42"
        assert talent.org_unit is None
        assert talent.current_position_since is None
        assert talent.performance_check is True
        assert talent.tenure_check is False
        assert talent.retirement_check is None
        assert talent.career_element_check is True
        assessment = session.get(TalentAssessment, talent.id)
        assert assessment is not None
        assert assessment.cross_function is None
        assert assessment.movement_notes is None


def test_source_workbook_refreshes_performance_check_and_tp_info_na(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        session.add(
            Talent(
                employee_ref="FICTIONAL-001",
                display_name="Fictional Successor",
                performance="Strong",
                performance_check=True,
                tp_info="TP1",
            )
        )
        session.commit()

    content = source_workbook_bytes(
        performance_check="N/A",
        tp_info="N/A",
    )
    with TestClient(app) as client:
        preview_payload = preview(client, content, "position-successor.xlsx").json()
        assert preview_payload["conflict_count"] == 0
        assert preview_payload["error_count"] == 0
        committed = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": preview_payload["preview_token"],
                "file_sha256": preview_payload["file_sha256"],
            },
        )

    assert committed.status_code == 200
    with session_factory() as session:
        talent = session.scalar(
            select(Talent).where(Talent.employee_ref == "FICTIONAL-001")
        )
        assert talent is not None
        assert talent.performance_check is None
        assert talent.tp_info == "N/A"
        talent_id = talent.id

    with TestClient(app) as client:
        card = client.get(
            f"/api/v1/talents/{talent_id}/successor-pool-card?year=2027"
        )

    assert card.status_code == 200
    assert card.json()["talent"]["tp_info"] == "N/A"
    checks = {item["code"]: item["status"] for item in card.json()["checks"]}
    assert checks["PERFORMANCE"] == "NOT_AVAILABLE"


def test_import_links_incumbent_when_successor_pool_contains_the_same_name(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        incumbent = Talent(
            employee_ref="FICTIONAL-INCUMBENT-001",
            display_name="Mr. Fictional Successor",
        )
        successor = Talent(
            employee_ref="FICTIONAL-001",
            display_name="Fictional Successor",
            successor_no="S900",
            org_unit="STALE/UNIT",
            grade="OLD",
            tp_info="TP1",
        )
        session.add_all([incumbent, successor])
        session.commit()
        incumbent_id = incumbent.id
        successor_id = successor.id

    workbook = load_workbook(BytesIO(source_workbook_bytes(
        performance_check="Not Meet",
        tp_info="TP3",
        org_unit="UPDATED/UNIT",
        career_elements_note="Updated fictional career note",
    )))
    overview = workbook["SPL Overview"]
    overview.cell(row=4, column=9, value="S1. Fictional Successor")
    overview.cell(row=4, column=11, value="S1. Fictional Successor")
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    content = buffer.getvalue()

    with TestClient(app) as client:
        preview_payload = preview(
            client,
            content,
            "position-successor.xlsx",
        ).json()
        assert preview_payload["conflict_count"] == 0
        assert preview_payload["error_count"] == 0
        committed = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": preview_payload["preview_token"],
                "file_sha256": preview_payload["file_sha256"],
            },
        )

    assert committed.status_code == 200
    with session_factory() as session:
        position = session.scalar(
            select(Position).where(
                Position.position_name == "Fictional Source Role"
            )
        )
        refreshed = session.get(Talent, successor_id)
        assert position is not None
        assert refreshed is not None
        assert position.incumbent_talent_id == successor_id
        assert position.incumbent_talent_id != incumbent_id
        assert refreshed.org_unit == "UPDATED/UNIT"
        assert refreshed.grade == "L3"
        assert refreshed.tp_info == "TP3"
        nominations = list(session.scalars(
            select(Nomination).where(
                Nomination.position_id == position.id,
                Nomination.is_deleted.is_(False),
            )
        ).all())
        assert {nomination.readiness for nomination in nominations} == {
            ReadinessLevel.READY_NOW,
            ReadinessLevel.READY_2_3_YEARS,
            ReadinessLevel.READY_3_PLUS_YEARS,
        }
        assert {nomination.talent_id for nomination in nominations} == {
            successor_id
        }
        position_id = position.id

    with TestClient(app) as client:
        dashboard_card = client.get(
            f"/api/v1/positions/{position_id}/talents/{successor_id}/talent-card",
            params={"year": 2027},
        )
        pool_card = client.get(
            f"/api/v1/talents/{successor_id}/successor-pool-card",
            params={"year": 2027},
        )

    assert dashboard_card.status_code == pool_card.status_code == 200
    dashboard_payload = dashboard_card.json()
    pool_payload = pool_card.json()
    for field in (
        "display_name",
        "org_unit",
        "grade",
        "location",
        "tp_info",
        "working_history",
    ):
        assert dashboard_payload["talent"][field] == pool_payload["talent"][field]
    assert dashboard_payload["assessment"] == pool_payload["assessment"]
