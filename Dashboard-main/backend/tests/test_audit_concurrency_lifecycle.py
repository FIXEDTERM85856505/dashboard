from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.main import app
from app.models.audit_log import AuditLog
from app.models.data_transfer import ImportBatch
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.repositories.unit_of_work import UnitOfWork


ADMIN_HEADERS = {"X-Local-Role": "admin"}


def seed_positions_and_talents(
    session_factory: sessionmaker[Session],
    *,
    position_count: int = 1,
    talent_count: int = 2,
) -> tuple[list[str], list[str]]:
    with UnitOfWork(session_factory) as unit_of_work:
        if unit_of_work.session is None:
            raise RuntimeError("UnitOfWork 未初始化。")
        positions = [
            unit_of_work.positions.add(
                Position(position_code=f"AUDIT/POSITION-{index}", division="AUDIT")
            )
            for index in range(1, position_count + 1)
        ]
        talents = [
            unit_of_work.talents.add(
                Talent(
                    employee_ref=f"AUDIT-TALENT-{index}",
                    display_name=f"示例审计人才{index}",
                )
            )
            for index in range(1, talent_count + 1)
        ]
        unit_of_work.session.flush()
        return [str(item.id) for item in positions], [str(item.id) for item in talents]


def create_nomination(
    client: TestClient,
    position_id: str,
    talent_id: str,
    readiness: str = "READY_NOW",
):
    return client.post(
        f"/api/v1/positions/{position_id}/nominations",
        json={
            "talent_id": talent_id,
            "readiness": readiness,
            "source_type": "DROPDOWN",
        },
    )


def calibration_url(position_id: str, talent_id: str, suffix: str = "") -> str:
    return (
        f"/api/v1/positions/{position_id}/talents/{talent_id}"
        f"/calibration/2027{suffix}"
    )


def workbook_for_position(position_code: str, position_name: str) -> bytes:
    workbook = Workbook()
    overview = workbook.active
    overview.title = "position overview"
    overview.append(["position_code", "position_name", "division"])
    overview.append([position_code, position_name, "AUDIT"])
    detail = workbook.create_sheet("position detail")
    detail.append(["position_code", "readiness"])
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def workbook_for_nomination(
    position_code: str,
    employee_ref: str,
    talent_name: str,
    nomination_note: str,
    *,
    incumbent: bool = False,
) -> bytes:
    workbook = Workbook()
    overview = workbook.active
    overview.title = "position overview"
    overview.append(
        ["position_code", "position_name", "division", "incumbent_employee_ref"]
    )
    overview.append(
        [position_code, "导入并发岗位", "AUDIT", employee_ref if incumbent else None]
    )
    detail = workbook.create_sheet("position detail")
    detail.append(
        [
            "position_code",
            "talent_employee_ref",
            "talent_name",
            "readiness",
            "nomination_note",
            "source_type",
        ]
    )
    detail.append(
        [position_code, employee_ref, talent_name, "Ready now", nomination_note, "dropdown"]
    )
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def preview_excel(client: TestClient, content: bytes):
    return client.post(
        "/api/v1/import/excel/preview",
        files={
            "file": (
                "audit.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )


def test_two_clients_only_one_nomination_update_wins_and_audit_is_sanitized(
    session_factory: sessionmaker[Session],
) -> None:
    positions, talents = seed_positions_and_talents(session_factory, talent_count=1)
    with TestClient(app) as client:
        created = create_nomination(client, positions[0], talents[0])
    nomination_id = created.json()["id"]
    version = created.json()["version"]

    def update_from_client(note: str) -> tuple[int, dict[str, object]]:
        with TestClient(app) as client:
            response = client.patch(
                f"/api/v1/nominations/{nomination_id}",
                json={"version": version, "nomination_note": note},
                headers={
                    "X-Request-ID": "concurrent-a" if note.endswith("甲") else "concurrent-b"
                },
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(update_from_client, ["敏感说明甲", "敏感说明乙"]))

    assert sorted(status for status, _ in results) == [200, 409]
    conflict = next(payload for status, payload in results if status == 409)
    assert conflict["error"]["code"] == "VERSION_CONFLICT"
    assert conflict["error"]["latest"]["version"] == 2

    with TestClient(app) as client:
        forbidden = client.get("/api/v1/audit")
        audit_response = client.get(
            "/api/v1/audit",
            params={"entity_type": "NOMINATION", "action": "UPDATE"},
            headers=ADMIN_HEADERS,
        )
    assert forbidden.status_code == 403
    assert audit_response.status_code == 200
    assert audit_response.json()["total"] == 1
    audit_item = audit_response.json()["items"][0]
    assert audit_item["changes"]["nomination_note"] == {"changed": True}
    assert "敏感说明" not in audit_response.text

    audit_id = audit_item["id"]
    with session_factory() as session:
        with pytest.raises(DBAPIError):
            session.execute(
                update(AuditLog)
                .where(AuditLog.id == audit_id)
                .values(actor="tampered")
            )
            session.commit()
        session.rollback()
        assert session.get(AuditLog, audit_id).actor == "local-development"


def test_soft_delete_recomputes_rules_and_admin_restore_rechecks_conflicts(
    session_factory: sessionmaker[Session],
) -> None:
    positions, talents = seed_positions_and_talents(session_factory)
    with TestClient(app) as client:
        first = create_nomination(client, positions[0], talents[0])
        second = create_nomination(
            client,
            positions[0],
            talents[1],
            "READY_2_3_YEARS",
        )
        deleted = client.delete(
            f"/api/v1/nominations/{first.json()['id']}",
            headers={"If-Match": str(first.json()["version"])},
        )
        after_delete = client.get(f"/api/v1/positions/{positions[0]}")
        forbidden_restore = client.post(
            f"/api/v1/nominations/{first.json()['id']}/restore",
            headers={"If-Match": "2"},
        )
        restored = client.post(
            f"/api/v1/nominations/{first.json()['id']}/restore",
            headers={**ADMIN_HEADERS, "If-Match": "2"},
        )
        after_restore = client.get(f"/api/v1/positions/{positions[0]}")

    assert second.status_code == 201
    assert deleted.status_code == 204
    assert sum(len(items) for items in after_delete.json()["nominations"].values()) == 1
    assert "RULE-01" in {item["code"] for item in after_delete.json()["reminders"]}
    assert forbidden_restore.status_code == 403
    assert restored.status_code == 200
    assert restored.json()["version"] == 3
    assert sum(len(items) for items in after_restore.json()["nominations"].values()) == 2
    assert "RULE-01" not in {item["code"] for item in after_restore.json()["reminders"]}
    with session_factory() as session:
        row = session.get(Nomination, first.json()["id"])
        assert row is not None and row.is_deleted is False

    with TestClient(app) as client:
        client.delete(
            f"/api/v1/nominations/{first.json()['id']}",
            headers={"If-Match": "3"},
        )
        replacement = create_nomination(client, positions[0], talents[0])
        conflicted = client.post(
            f"/api/v1/nominations/{first.json()['id']}/restore",
            headers={**ADMIN_HEADERS, "If-Match": "4"},
        )
    assert replacement.status_code == 201
    assert conflicted.status_code == 409
    assert conflicted.json()["error"]["code"] == "NOMINATION_RESTORE_CONFLICT"


def test_restore_rechecks_talent_position_limit(
    session_factory: sessionmaker[Session],
) -> None:
    positions, talents = seed_positions_and_talents(
        session_factory,
        position_count=3,
        talent_count=1,
    )
    with TestClient(app) as client:
        original = create_nomination(client, positions[0], talents[0])
        client.delete(
            f"/api/v1/nominations/{original.json()['id']}",
            headers={"If-Match": "1"},
        )
        assert create_nomination(client, positions[1], talents[0]).status_code == 201
        assert create_nomination(client, positions[2], talents[0]).status_code == 201
        restored = client.post(
            f"/api/v1/nominations/{original.json()['id']}/restore",
            headers={**ADMIN_HEADERS, "If-Match": "2"},
        )
    assert restored.status_code == 409
    assert restored.json()["error"]["code"] == "TALENT_POSITION_LIMIT"


def test_calibration_versions_submit_read_only_and_admin_reopen(
    session_factory: sessionmaker[Session],
) -> None:
    positions, talents = seed_positions_and_talents(session_factory, talent_count=1)
    with UnitOfWork(session_factory) as unit_of_work:
        unit_of_work.nominations.add(
            Nomination(
                position_id=positions[0],
                talent_id=talents[0],
                readiness=ReadinessLevel.READY_NOW,
                source_type=NominationSource.DROPDOWN,
                created_by="test",
                updated_by="test",
            )
        )

    with TestClient(app) as client:
        assessment = client.patch(
            f"/api/v1/talents/{talents[0]}/assessment",
            json={"version": 0, "competency_leadership": "敏感评估原文"},
        )
        stale_assessment = client.patch(
            f"/api/v1/talents/{talents[0]}/assessment",
            json={"version": 0, "cross_division": True},
        )
        draft = client.put(
            calibration_url(positions[0], talents[0]),
            json={"version": 0, "ready_now_result": "敏感会议原文"},
        )
        stale_draft = client.put(
            calibration_url(positions[0], talents[0]),
            json={"version": 0, "development_action": "不会覆盖"},
        )
        submitted = client.post(
            calibration_url(positions[0], talents[0], "/submit"),
            json={"version": draft.json()["version"]},
        )
        repeated_submit = client.post(
            calibration_url(positions[0], talents[0], "/submit"),
            json={"version": draft.json()["version"]},
        )
        read_only = client.put(
            calibration_url(positions[0], talents[0]),
            json={"version": submitted.json()["version"], "development_action": "禁止修改"},
        )
        forbidden_reopen = client.post(
            calibration_url(positions[0], talents[0], "/reopen"),
            json={"version": submitted.json()["version"]},
        )
        reopened = client.post(
            calibration_url(positions[0], talents[0], "/reopen"),
            json={"version": submitted.json()["version"]},
            headers=ADMIN_HEADERS,
        )
        updated = client.put(
            calibration_url(positions[0], talents[0]),
            json={"version": reopened.json()["version"], "development_action": "重开后更新"},
        )

    assert assessment.status_code == 200 and assessment.json()["version"] == 1
    assert stale_assessment.status_code == 409
    assert stale_assessment.json()["error"]["latest"]["version"] == 1
    assert draft.status_code == 200 and draft.json()["version"] == 1
    assert stale_draft.status_code == 409
    assert submitted.json()["meeting_status"] == "SUBMITTED"
    assert submitted.json()["version"] == 2
    assert repeated_submit.status_code == 409
    assert repeated_submit.json()["error"]["code"] == "VERSION_CONFLICT"
    assert read_only.status_code == 409
    assert read_only.json()["error"]["code"] == "CALIBRATION_SUBMITTED_READ_ONLY"
    assert forbidden_reopen.status_code == 403
    assert reopened.json()["meeting_status"] == "REOPENED"
    assert reopened.json()["version"] == 3
    assert updated.json()["meeting_status"] == "REOPENED"
    assert updated.json()["version"] == 4

    with session_factory() as session:
        logs = list(
            session.scalars(
                select(AuditLog).where(
                    AuditLog.entity_type.in_(["ASSESSMENT", "CALIBRATION_RESULT"])
                )
            ).all()
        )
    assert {item.action for item in logs}.issuperset(
        {"CREATE", "SUBMIT", "REOPEN", "UPDATE"}
    )
    serialized_changes = str([item.changes for item in logs])
    assert "敏感评估原文" not in serialized_changes
    assert "敏感会议原文" not in serialized_changes


def test_import_position_version_and_import_export_audit_are_transactional(
    session_factory: sessionmaker[Session],
) -> None:
    with UnitOfWork(session_factory) as unit_of_work:
        position = unit_of_work.positions.add(
            Position(
                position_code="AUDIT/IMPORT-001",
                position_name="导入前",
                division="AUDIT",
            )
        )
        unit_of_work.session.flush()
        position_id = position.id
    content = workbook_for_position("AUDIT/IMPORT-001", "导入更新")
    with TestClient(app) as client:
        stale_preview = preview_excel(client, content).json()
    with session_factory() as session:
        position = session.get(Position, position_id)
        assert position is not None
        position.position_name = "并发更新"
        position.version += 1
        session.commit()
    with TestClient(app) as client:
        stale_commit = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": stale_preview["preview_token"],
                "file_sha256": stale_preview["file_sha256"],
            },
        )
    assert stale_commit.status_code == 409
    assert stale_commit.json()["error"]["code"] == "VERSION_CONFLICT"
    assert stale_commit.json()["error"]["latest"]["version"] == 2
    with session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "IMPORT")
        ) == 0

    with TestClient(app) as client:
        fresh_preview = preview_excel(client, content).json()
        committed = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": fresh_preview["preview_token"],
                "file_sha256": fresh_preview["file_sha256"],
            },
            headers={"X-Request-ID": "import-request"},
        )
        exported = client.get(
            "/api/v1/export/excel",
            params={"division": "AUDIT", "q": "虚构员工姓名"},
            headers={"X-Request-ID": "export-request"},
        )
    assert committed.status_code == 200
    assert exported.status_code == 200
    with session_factory() as session:
        position = session.get(Position, position_id)
        assert position is not None
        assert position.position_name == "导入更新"
        assert position.version == 3
        actions = set(session.scalars(select(AuditLog.action)).all())
        position_audit = session.scalar(
            select(AuditLog).where(
                AuditLog.entity_type == "POSITION",
                AuditLog.entity_id == position_id,
                AuditLog.action == "UPDATE",
            )
        )
        export_audit = session.scalar(
            select(AuditLog).where(AuditLog.action == "EXPORT")
        )
    assert {"IMPORT", "EXPORT"}.issubset(actions)
    assert position_audit is not None
    assert position_audit.request_id == "import-request"
    assert export_audit is not None
    assert export_audit.changes["filter_params"]["after"]["q_provided"] is True
    assert "虚构员工姓名" not in str(export_audit.changes)


def test_two_nomination_only_imports_use_locked_version_check(
    session_factory: sessionmaker[Session],
) -> None:
    positions, talents = seed_positions_and_talents(session_factory, talent_count=1)
    with TestClient(app) as client:
        created = create_nomination(client, positions[0], talents[0])
    assert created.status_code == 201

    with session_factory() as session:
        position = session.get(Position, positions[0])
        talent = session.get(Talent, talents[0])
        assert position is not None and talent is not None
        position_code = position.position_code
        employee_ref = talent.employee_ref
        talent_name = talent.display_name
    assert employee_ref is not None

    previews = []
    for note in ("并发导入说明甲", "并发导入说明乙"):
        content = workbook_for_nomination(position_code, employee_ref, talent_name, note)
        with TestClient(app) as client:
            response = preview_excel(client, content)
        assert response.status_code == 200
        previews.append(response.json())

    # 隔离 Nomination 的并发路径，避免 Position 锁提前串行化两个批次。
    with session_factory() as session:
        for preview in previews:
            batch = session.get(ImportBatch, UUID(preview["batch_id"]))
            assert batch is not None
            payload = dict(batch.preview_payload)
            payload["positions"] = []
            payload["talents"] = []
            batch.preview_payload = payload
        session.commit()

    def commit(preview: dict[str, object]) -> tuple[int, dict[str, object]]:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/import/excel/commit",
                json={
                    "preview_token": preview["preview_token"],
                    "file_sha256": preview["file_sha256"],
                },
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(commit, previews))

    assert sorted(status for status, _ in results) == [200, 409]
    conflict = next(payload for status, payload in results if status == 409)
    assert conflict["error"]["code"] == "VERSION_CONFLICT"
    assert conflict["error"]["latest"]["version"] == 2


def test_import_audits_incumbent_and_sanitizes_talent_fields(
    session_factory: sessionmaker[Session],
) -> None:
    positions, talents = seed_positions_and_talents(session_factory, talent_count=1)
    with session_factory() as session:
        position = session.get(Position, positions[0])
        talent = session.get(Talent, talents[0])
        assert position is not None and talent is not None and talent.employee_ref is not None
        content = workbook_for_nomination(
            position.position_code,
            talent.employee_ref,
            "虚构导入姓名",
            "虚构导入说明",
            incumbent=True,
        )
        position_id = position.id
        talent_id = talent.id

    with TestClient(app) as client:
        preview = preview_excel(client, content).json()
        committed = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": preview["preview_token"],
                "file_sha256": preview["file_sha256"],
            },
        )
    assert committed.status_code == 200

    with session_factory() as session:
        position_audit = session.scalar(
            select(AuditLog).where(
                AuditLog.entity_type == "POSITION",
                AuditLog.entity_id == position_id,
                AuditLog.action == "UPDATE",
            )
        )
        talent_audit = session.scalar(
            select(AuditLog).where(
                AuditLog.entity_type == "TALENT",
                AuditLog.entity_id == talent_id,
                AuditLog.action == "UPDATE",
            )
        )
    assert position_audit is not None
    assert position_audit.changes["incumbent_talent_id"]["after"] == str(talent_id)
    assert talent_audit is not None
    assert talent_audit.changes["display_name"] == {"changed": True}
    assert "虚构导入姓名" not in str(talent_audit.changes)


def test_old_import_preview_cannot_update_soft_delete_replacement(
    session_factory: sessionmaker[Session],
) -> None:
    positions, talents = seed_positions_and_talents(session_factory, talent_count=1)
    with TestClient(app) as client:
        original = create_nomination(client, positions[0], talents[0])
    assert original.status_code == 201

    with session_factory() as session:
        position = session.get(Position, positions[0])
        talent = session.get(Talent, talents[0])
        assert position is not None and talent is not None and talent.employee_ref is not None
        content = workbook_for_nomination(
            position.position_code,
            talent.employee_ref,
            talent.display_name,
            "旧预览不得写入",
        )

    with TestClient(app) as client:
        preview = preview_excel(client, content).json()
        deleted = client.delete(
            f"/api/v1/nominations/{original.json()['id']}",
            headers={"If-Match": str(original.json()["version"])},
        )
        replacement = create_nomination(client, positions[0], talents[0])
        stale_commit = client.post(
            "/api/v1/import/excel/commit",
            json={
                "preview_token": preview["preview_token"],
                "file_sha256": preview["file_sha256"],
            },
        )

    assert deleted.status_code == 204
    assert replacement.status_code == 201
    assert stale_commit.status_code == 409
    assert stale_commit.json()["error"]["code"] == "VERSION_CONFLICT"
    assert stale_commit.json()["error"]["latest"]["id"] == replacement.json()["id"]
    with session_factory() as session:
        replacement_row = session.get(Nomination, replacement.json()["id"])
        assert replacement_row is not None
        assert replacement_row.nomination_note is None
        assert replacement_row.version == 1
