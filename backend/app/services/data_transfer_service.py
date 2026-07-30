from __future__ import annotations

import hashlib
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.config import Settings
from app.core.domain_errors import (
    DomainConflict,
    DomainError,
    DomainInvalid,
    translate_integrity_error,
)
from app.models.calibration_result import CalibrationResult
from app.models.data_transfer import ExportEvent, ImportBatch, ImportRowSource
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.models.talent_assessment import TalentAssessment
from app.schemas.data_transfer import (
    ExcelCommitResponse,
    ExcelPreviewResponse,
)
from app.services.dashboard_service import DashboardFilters, DashboardService
from app.services.excel_parser import ExcelImportParser, ParseIssue, ParsedWorkbook
from app.services.rule_service import RuleService
from app.services.audit_service import AuditService


POSITION_AUDIT_FIELDS = (
    "position_code",
    "position_name",
    "position_level",
    "division",
    "function_name",
    "location",
    "incumbent_talent_id",
    "incumbent_name_snapshot",
    "vacancy_risk",
    "vacancy_triggers",
    "estimated_timeline",
    "span_of_control",
    "is_active",
    "version",
)
NOMINATION_AUDIT_FIELDS = (
    "position_id",
    "talent_id",
    "readiness",
    "source_type",
    "manual_input",
    "nomination_note",
    "cross_gb",
    "cross_function",
    "position_mapping",
    "movement_year",
    "sort_order",
    "status",
    "version",
    "is_deleted",
)
TALENT_AUDIT_FIELDS = (
    "employee_ref",
    "age",
    "successor_no",
    "display_name",
    "org_unit",
    "grade",
    "division",
    "function_name",
    "location",
    "performance",
    "tp_info",
    "tp_year",
    "current_position_since",
    "retirement_countdown",
    "tenure_count",
    "is_unstable",
    "key_to_retain",
    "performance_check",
    "tenure_check",
    "retirement_check",
    "career_element_check",
    "working_history",
    "position_nomination",
    "readiness_recommendation",
    "version",
)
MEETING_POSITION_EXPORT_HEADERS = (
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
)
MEETING_TALENT_EXPORT_HEADERS = (
    "No.",
    "Name",
    "Local ID",
    "Age",
    "Org Unit",
    "Salary Grade",
    "Working Location",
    "Position Since",
    "Working History",
    "SPL Comment-Competency & Leadership",
    "SPL Comment-Potential & Willingness",
    "Career Elment Notes",
    "Cross-division",
    "Cross-function",
    "International",
    "Project",
    "Leadership",
    "Performance Check",
    "Tenure Check",
    "Retirement Check",
    "TP info",
    "TP2 Career Element Check",
    "Readiness Level",
    "Successor for Position",
    "Next Step Development",
    "Cross-GB",
    "Cross-function",
    "Position Mapping",
    "Year of Movement(plan)",
    "Follow Up Action",
    "Responsible",
    "Tracking Time",
)
MEETING_READINESS_LABELS = {
    ReadinessLevel.READY_NOW: "Ready-Now",
    ReadinessLevel.READY_2_3_YEARS: "2–3 yrs ready",
    ReadinessLevel.READY_3_PLUS_YEARS: "3yrs+ ready",
}


class DataTransferService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    def preview_excel(
        self,
        content: bytes,
        filename: str | None,
        actor: str,
    ) -> ExcelPreviewResponse:
        if not filename or not filename.lower().endswith(".xlsx"):
            raise DomainInvalid("EXCEL_FILE_TYPE_INVALID", "只允许上传 .xlsx 文件。")
        if not content:
            raise DomainInvalid("EXCEL_FILE_EMPTY", "上传的 Excel 文件为空。")
        if len(content) > self.settings.excel_max_file_bytes:
            raise DomainInvalid("EXCEL_FILE_TOO_LARGE", "上传文件超过大小限制。")

        parsed = ExcelImportParser(
            max_rows=self.settings.excel_max_rows,
            max_cell_length=self.settings.excel_max_cell_length,
        ).parse(content)
        self._resolve_source_positions(parsed)
        payload = self._build_preview_payload(parsed)
        file_sha256 = hashlib.sha256(content).hexdigest()
        preview_token = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=self.settings.excel_preview_ttl_minutes
        )
        batch = ImportBatch(
            file_sha256=file_sha256,
            token_hash=self._token_hash(preview_token),
            status="PREVIEWED",
            expires_at=expires_at,
            preview_payload=payload,
            created_by=actor,
        )
        self.session.add(batch)
        self.session.commit()
        return ExcelPreviewResponse(
            batch_id=batch.id,
            preview_token=preview_token,
            file_sha256=file_sha256,
            expires_at=expires_at,
            add_count=int(payload["add_count"]),
            update_count=int(payload["update_count"]),
            conflict_count=int(payload["conflict_count"]),
            error_count=int(payload["error_count"]),
            rows=payload["rows"],
        )

    def commit_excel(
        self,
        preview_token: str,
        file_sha256: str,
        request_id: str,
    ) -> ExcelCommitResponse:
        batch = self.session.scalar(
            select(ImportBatch)
            .where(ImportBatch.token_hash == self._token_hash(preview_token))
            .with_for_update()
        )
        if batch is None:
            raise DomainConflict("IMPORT_PREVIEW_NOT_FOUND", "导入预览不存在或已失效。")
        if not secrets.compare_digest(batch.file_sha256, file_sha256):
            raise DomainConflict("IMPORT_FILE_HASH_MISMATCH", "文件哈希与预览不一致。")
        if batch.status == "COMMITTED" and batch.result_summary is not None:
            return ExcelCommitResponse(**batch.result_summary)
        if batch.expires_at < datetime.now(timezone.utc):
            raise DomainConflict("IMPORT_PREVIEW_EXPIRED", "导入预览已过期，请重新预览。")

        payload = batch.preview_payload
        if int(payload["conflict_count"]) or int(payload["error_count"]):
            raise DomainConflict(
                "IMPORT_PREVIEW_HAS_ISSUES",
                "预览仍有冲突或错误，不能提交。",
            )

        source_count = 0
        try:
            positions, position_before = self._apply_positions(
                batch,
                payload["positions"],
            )
            talents = self._apply_talents(
                batch,
                payload["talents"],
                request_id,
            )
            self._apply_incumbents(payload["positions"], positions, talents)
            self._record_position_audits(
                batch,
                payload["positions"],
                positions,
                position_before,
                request_id,
            )
            source_count += len(payload["positions"]) + len(payload["talents"])
            source_count += self._apply_nominations(
                batch,
                payload["nominations"],
                positions,
                talents,
                request_id,
            )
            summary = {
                "batch_id": str(batch.id),
                "status": "COMMITTED",
                "add_count": int(payload["add_count"]),
                "update_count": int(payload["update_count"]),
                "row_count": source_count,
            }
            batch.status = "COMMITTED"
            batch.committed_at = datetime.now(timezone.utc)
            batch.result_summary = summary
            AuditService(self.session).record(
                "IMPORT_BATCH",
                batch.id,
                "IMPORT",
                batch.created_by,
                request_id,
                {},
                {
                    "add_count": payload["add_count"],
                    "update_count": payload["update_count"],
                    "row_count": source_count,
                },
            )
            # 成功后不长期保留包含人员字段的规范化预览。
            batch.preview_payload = {
                "add_count": payload["add_count"],
                "update_count": payload["update_count"],
                "conflict_count": 0,
                "error_count": 0,
                "rows": [],
                "positions": [],
                "talents": [],
                "nominations": [],
            }
            self.session.commit()
            return ExcelCommitResponse(**summary)
        except DomainError:
            self.session.rollback()
            raise
        except IntegrityError as error:
            self.session.rollback()
            raise translate_integrity_error(error) from error

    def export_excel(
        self,
        filters: DashboardFilters,
        actor: str,
        request_id: str,
    ) -> tuple[bytes, int, UUID]:
        positions = DashboardService(self.session).list_positions_for_export(filters)
        workbook = Workbook()
        overview = workbook.active
        overview.title = "position overview"
        detail = workbook.create_sheet("position detail")
        overview.append(
            [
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
        )
        detail.append(
            [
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
        )
        detail_count = 0
        for position in positions:
            active_nominations = sorted(
                (item for item in position.nominations if not item.is_deleted),
                key=lambda item: (item.sort_order, str(item.id)),
            )
            names_by_readiness: dict[ReadinessLevel, list[str]] = {
                ReadinessLevel.READY_NOW: [],
                ReadinessLevel.READY_2_3_YEARS: [],
                ReadinessLevel.READY_3_PLUS_YEARS: [],
            }
            for nomination in active_nominations:
                candidate_name = (
                    nomination.talent.display_name
                    if nomination.talent is not None
                    else nomination.manual_input
                )
                if candidate_name:
                    names_by_readiness[nomination.readiness].append(
                        str(self._excel_safe(candidate_name))
                    )

            safe_position_code = str(self._excel_safe(position.position_code))
            safe_position_name = self._excel_safe(position.position_name)
            position_label = (
                f"{safe_position_code} · {safe_position_name}"
                if safe_position_name
                else safe_position_code
            )
            overview.append(
                [
                    self._excel_safe(position.division),
                    self._excel_safe(position.function_name),
                    position_label,
                    self._excel_safe(position.position_level),
                    self._excel_safe(position.location),
                    self._excel_safe(
                        position.incumbent.display_name
                        if position.incumbent is not None
                        else position.incumbent_name_snapshot
                    ),
                    "Risk" if position.vacancy_risk else "No risk",
                    "; ".join(names_by_readiness[ReadinessLevel.READY_NOW]) or None,
                    "; ".join(names_by_readiness[ReadinessLevel.READY_2_3_YEARS]) or None,
                    "; ".join(names_by_readiness[ReadinessLevel.READY_3_PLUS_YEARS]) or None,
                ]
            )
            for nomination in active_nominations:
                talent = nomination.talent
                detail.append(
                    [
                        self._excel_safe(position.position_code),
                        self._excel_safe(talent.employee_ref if talent else None),
                        self._excel_safe(talent.display_name if talent else None),
                        self._excel_safe(talent.division if talent else None),
                        self._excel_safe(talent.function_name if talent else None),
                        self._excel_safe(talent.location if talent else None),
                        talent.current_position_since if talent else None,
                        nomination.readiness.value,
                        "Y" if nomination.cross_gb else "N",
                        self._excel_safe(nomination.nomination_note),
                        nomination.source_type.value,
                        self._excel_safe(nomination.manual_input),
                    ]
                )
                detail_count += 1

        buffer = BytesIO()
        workbook.save(buffer)
        workbook.close()
        row_count = len(positions) + detail_count
        sanitized_filters = {
            # 自由文本可能是人员姓名，审计与导出事件只记录是否使用。
            "q_provided": bool(filters.q and filters.q.strip()),
            "position_level": filters.position_level,
            "division": filters.division,
            "function_name": filters.function_name,
            "location": filters.location,
            "vacancy_risk": filters.vacancy_risk,
        }
        event = ExportEvent(
            filter_params=sanitized_filters,
            row_count=row_count,
            created_by=actor,
        )
        self.session.add(event)
        self.session.flush()
        AuditService(self.session).record(
            "EXPORT_EVENT",
            event.id,
            "EXPORT",
            actor,
            request_id,
            {},
            {"row_count": row_count, "filter_params": sanitized_filters},
        )
        self.session.commit()
        return buffer.getvalue(), row_count, event.id

    def export_meeting_dashboard_excel(
        self,
        actor: str,
        request_id: str,
    ) -> tuple[bytes, int, UUID]:
        positions = list(
            self.session.execute(
                select(Position)
                .where(Position.is_active.is_(True))
                .options(
                    joinedload(Position.incumbent),
                    selectinload(Position.nominations).joinedload(
                        Nomination.talent
                    ),
                )
                .order_by(Position.position_code, Position.id)
            )
            .unique()
            .scalars()
            .all()
        )
        talents = list(
            self.session.execute(
                select(Talent)
                .where(
                    Talent.is_active.is_(True),
                    Talent.successor_no.is_not(None),
                )
                .options(
                    joinedload(Talent.assessment),
                    selectinload(Talent.nominations).joinedload(
                        Nomination.position
                    ),
                )
                .order_by(Talent.successor_no, Talent.id)
            )
            .unique()
            .scalars()
            .all()
        )
        talent_ids = [talent.id for talent in talents]
        calibration_results = (
            list(
                self.session.scalars(
                    select(CalibrationResult)
                    .where(CalibrationResult.talent_id.in_(talent_ids))
                    .options(
                        selectinload(CalibrationResult.readiness_tracking)
                    )
                    .order_by(
                        CalibrationResult.calibration_year.desc(),
                        CalibrationResult.updated_at.desc(),
                        CalibrationResult.id.desc(),
                    )
                ).all()
            )
            if talent_ids
            else []
        )
        latest_result_by_context: dict[tuple[UUID, UUID], CalibrationResult] = {}
        for result in calibration_results:
            latest_result_by_context.setdefault(
                (result.position_id, result.talent_id),
                result,
            )

        workbook = Workbook()
        position_sheet = workbook.active
        position_sheet.title = "Export-Position"
        talent_sheet = workbook.create_sheet("Export-Talent")
        position_sheet.append(MEETING_POSITION_EXPORT_HEADERS)
        talent_sheet.append(MEETING_TALENT_EXPORT_HEADERS)

        for position in positions:
            active_nominations = sorted(
                (
                    nomination
                    for nomination in position.nominations
                    if not nomination.is_deleted
                ),
                key=lambda nomination: (
                    nomination.sort_order,
                    str(nomination.id),
                ),
            )
            names_by_readiness: dict[ReadinessLevel, list[str]] = {
                readiness: [] for readiness in ReadinessLevel
            }
            for nomination in active_nominations:
                name = (
                    nomination.talent.display_name
                    if nomination.talent is not None
                    else nomination.manual_input
                )
                if name:
                    names_by_readiness[nomination.readiness].append(name)
            position_sheet.append(
                [
                    self._excel_safe(position.position_code),
                    self._excel_safe(position.division),
                    self._excel_safe(position.function_name),
                    self._excel_safe(position.position_level),
                    self._excel_safe(position.location),
                    self._excel_safe(
                        position.incumbent.display_name
                        if position.incumbent is not None
                        else position.incumbent_name_snapshot
                    ),
                    self._excel_boolean(position.vacancy_risk),
                    self._excel_safe(
                        "; ".join(
                            names_by_readiness[ReadinessLevel.READY_NOW]
                        )
                        or None
                    ),
                    self._excel_safe(
                        "; ".join(
                            names_by_readiness[
                                ReadinessLevel.READY_2_3_YEARS
                            ]
                        )
                        or None
                    ),
                    self._excel_safe(
                        "; ".join(
                            names_by_readiness[
                                ReadinessLevel.READY_3_PLUS_YEARS
                            ]
                        )
                        or None
                    ),
                ]
            )

        talent_row_count = 0
        for talent in talents:
            active_nominations = sorted(
                (
                    nomination
                    for nomination in talent.nominations
                    if not nomination.is_deleted
                    and nomination.position is not None
                    and nomination.position.is_active
                ),
                key=lambda nomination: (
                    nomination.position.position_code,
                    nomination.readiness.value,
                    nomination.sort_order,
                    str(nomination.id),
                ),
            )
            contexts: list[Nomination | None] = [*active_nominations] or [None]
            for nomination in contexts:
                position = nomination.position if nomination is not None else None
                result = (
                    latest_result_by_context.get((position.id, talent.id))
                    if position is not None
                    else None
                )
                tracking = (
                    next(
                        (
                            row
                            for row in result.readiness_tracking
                            if row.nomination_id == nomination.id
                        ),
                        None,
                    )
                    if result is not None and nomination is not None
                    else None
                )
                assessment = talent.assessment
                readiness = (
                    nomination.readiness
                    if nomination is not None
                    else talent.readiness_recommendation
                )
                cross_gb = (
                    tracking.cross_gb
                    if tracking is not None and tracking.cross_gb is not None
                    else nomination.cross_gb
                    if nomination is not None
                    else None
                )
                cross_function = (
                    tracking.cross_function
                    if tracking is not None
                    and tracking.cross_function is not None
                    else nomination.cross_function
                    if nomination is not None
                    else None
                )
                talent_sheet.append(
                    [
                        self._excel_safe(talent.successor_no),
                        self._excel_safe(talent.display_name),
                        self._excel_safe(talent.employee_ref),
                        self._excel_safe(talent.age),
                        self._excel_safe(talent.org_unit),
                        self._excel_safe(talent.grade),
                        self._excel_safe(talent.location),
                        talent.current_position_since,
                        self._excel_safe(talent.working_history),
                        self._excel_safe(
                            assessment.competency_leadership
                            if assessment is not None
                            else None
                        ),
                        self._excel_safe(
                            assessment.potential_willingness
                            if assessment is not None
                            else None
                        ),
                        self._excel_safe(
                            assessment.movement_notes
                            if assessment is not None
                            else None
                        ),
                        self._excel_boolean(
                            assessment.cross_division
                            if assessment is not None
                            else None
                        ),
                        self._excel_boolean(
                            assessment.cross_function
                            if assessment is not None
                            else None
                        ),
                        self._excel_boolean(
                            assessment.international_experience
                            if assessment is not None
                            else None
                        ),
                        self._excel_boolean(
                            assessment.project_experience
                            if assessment is not None
                            else None
                        ),
                        self._excel_boolean(
                            assessment.leadership_experience
                            if assessment is not None
                            else None
                        ),
                        self._excel_check(talent.performance_check),
                        self._excel_check(talent.tenure_check),
                        self._excel_check(talent.retirement_check),
                        self._excel_safe(talent.tp_info),
                        self._excel_check(talent.career_element_check),
                        self._meeting_readiness_label(readiness),
                        self._excel_safe(
                            position.position_code
                            if position is not None
                            else talent.position_nomination
                        ),
                        self._excel_safe(
                            tracking.next_step_development
                            if tracking is not None
                            else None
                        ),
                        self._excel_boolean(cross_gb),
                        self._excel_boolean(cross_function),
                        self._excel_safe(
                            tracking.position_mapping
                            if tracking is not None
                            else nomination.position_mapping
                            if nomination is not None
                            else None
                        ),
                        self._excel_safe(
                            tracking.movement_year
                            if tracking is not None
                            else nomination.movement_year
                            if nomination is not None
                            else None
                        ),
                        self._excel_safe(
                            tracking.follow_up_action
                            if tracking is not None
                            else None
                        ),
                        self._excel_safe(
                            tracking.responsible
                            if tracking is not None
                            else None
                        ),
                        self._excel_safe(
                            tracking.tracking_time
                            if tracking is not None
                            else None
                        ),
                    ]
                )
                talent_row_count += 1

        self._format_export_sheet(position_sheet)
        self._format_export_sheet(talent_sheet)
        buffer = BytesIO()
        workbook.save(buffer)
        workbook.close()

        row_count = len(positions) + talent_row_count
        filter_params = {
            "workbook": "meeting_dashboard",
            "sheets": ["Export-Position", "Export-Talent"],
        }
        event = ExportEvent(
            filter_params=filter_params,
            row_count=row_count,
            created_by=actor,
        )
        self.session.add(event)
        self.session.flush()
        AuditService(self.session).record(
            "EXPORT_EVENT",
            event.id,
            "EXPORT",
            actor,
            request_id,
            {},
            {"row_count": row_count, "filter_params": filter_params},
        )
        self.session.commit()
        return buffer.getvalue(), row_count, event.id

    def export_position_incumbent_excel(
        self,
        actor: str,
        request_id: str,
    ) -> tuple[bytes, int, UUID]:
        positions = list(
            self.session.execute(
                select(Position)
                .where(Position.is_active.is_(True))
                .options(
                    joinedload(Position.incumbent).joinedload(Talent.assessment)
                )
                .order_by(Position.position_code, Position.id)
            )
            .unique()
            .scalars()
            .all()
        )
        workbook = Workbook()
        overview = workbook.active
        overview.title = "position overview"
        detail = workbook.create_sheet("position detail")
        overview.append(
            [
                "position_code",
                "position_name",
                "position_level",
                "division",
                "function_name",
                "location",
                "vacancy_risk",
                "vacancy_triggers",
                "estimated_timeline",
                "incumbent_employee_ref",
                "incumbent_name",
            ]
        )
        detail.append(
            [
                "position_code",
                "talent_employee_ref",
                "talent_name",
                "talent_division",
                "talent_function",
                "talent_location",
                "grade",
                "performance",
                "tp_info",
                "tp_date",
                "current_position_since",
                "retirement_countdown",
                "tenure_count",
                "is_unstable",
                "key_to_retain",
                "is_active",
                "version",
                "cross_division",
                "cross_function",
                "international_experience",
                "leadership_experience",
                "project_experience",
                "movement_notes",
            ]
        )

        detail_count = 0
        for position in positions:
            talent = position.incumbent
            overview.append(
                [
                    self._excel_safe(position.position_code),
                    self._excel_safe(position.position_name),
                    self._excel_safe(position.position_level),
                    self._excel_safe(position.division),
                    self._excel_safe(position.function_name),
                    self._excel_safe(position.location),
                    "Y" if position.vacancy_risk else "N",
                    self._excel_safe(position.vacancy_triggers),
                    self._excel_safe(position.estimated_timeline),
                    self._excel_safe(talent.employee_ref if talent else None),
                    self._excel_safe(
                        talent.display_name
                        if talent is not None
                        else position.incumbent_name_snapshot
                    ),
                ]
            )
            # 无内部唯一标识的历史人员不能安全回导，保留在 overview 供人工补齐。
            if talent is None or talent.employee_ref is None:
                continue
            assessment = talent.assessment
            detail.append(
                [
                    self._excel_safe(position.position_code),
                    self._excel_safe(talent.employee_ref),
                    self._excel_safe(talent.display_name),
                    self._excel_safe(talent.division),
                    self._excel_safe(talent.function_name),
                    self._excel_safe(talent.location),
                    self._excel_safe(talent.grade),
                    self._excel_safe(talent.performance),
                    self._excel_safe(talent.tp_info),
                    talent.tp_year,
                    talent.current_position_since,
                    self._excel_safe(talent.retirement_countdown),
                    self._excel_safe(talent.tenure_count),
                    self._excel_boolean(talent.is_unstable),
                    self._excel_boolean(talent.key_to_retain),
                    "Y" if talent.is_active else "N",
                    talent.version,
                    self._excel_boolean(
                        assessment.cross_division if assessment else None
                    ),
                    self._excel_boolean(
                        assessment.cross_function if assessment else None
                    ),
                    self._excel_boolean(
                        assessment.international_experience if assessment else None
                    ),
                    self._excel_boolean(
                        assessment.leadership_experience if assessment else None
                    ),
                    self._excel_boolean(
                        assessment.project_experience if assessment else None
                    ),
                    self._excel_safe(
                        assessment.movement_notes if assessment else None
                    ),
                ]
            )
            detail_count += 1

        buffer = BytesIO()
        workbook.save(buffer)
        workbook.close()
        row_count = len(positions) + detail_count
        event = ExportEvent(
            filter_params={"workbook": "position_incumbent"},
            row_count=row_count,
            created_by=actor,
        )
        self.session.add(event)
        self.session.flush()
        AuditService(self.session).record(
            "EXPORT_EVENT",
            event.id,
            "EXPORT",
            actor,
            request_id,
            {},
            {
                "row_count": row_count,
                "filter_params": {"workbook": "position_incumbent"},
            },
        )
        self.session.commit()
        return buffer.getvalue(), row_count, event.id

    def _resolve_source_positions(self, parsed: ParsedWorkbook) -> None:
        source_positions = [
            item for item in parsed.positions if "position_code" not in item.data
        ]
        if not source_positions:
            return

        existing_positions = list(self.session.scalars(select(Position)).all())
        existing_by_name: dict[str, list[Position]] = {}
        used_codes = {position.position_code.upper() for position in existing_positions}
        for position in existing_positions:
            for value in (position.position_name, position.position_code):
                if value:
                    existing_by_name.setdefault(
                        ExcelImportParser._source_key(value), []
                    ).append(position)
        next_number = max(
            (
                int(code[4:])
                for code in used_codes
                if code.startswith("POS-") and code[4:].isdigit()
            ),
            default=0,
        )
        code_by_source: dict[str, str] = {}
        for item in source_positions:
            source_name = str(item.data["position_source_name"])
            source_key = ExcelImportParser._source_key(source_name)
            matches = {position.id: position for position in existing_by_name.get(source_key, [])}
            if len(matches) > 1:
                parsed.issues.append(
                    ParseIssue(
                        sheet=item.sheet,
                        row=item.row,
                        code="POSITION_SOURCE_AMBIGUOUS",
                        message="Position Pool 的 Position 匹配到多个现有岗位。",
                    )
                )
                continue
            if matches:
                position_code = next(iter(matches.values())).position_code.upper()
            else:
                while True:
                    next_number += 1
                    position_code = f"POS-{next_number:04d}"
                    if position_code not in used_codes:
                        used_codes.add(position_code)
                        break
            item.data["position_code"] = position_code
            code_by_source[source_key] = position_code

        for item in parsed.details:
            if "position_code" in item.data:
                continue
            source_name = str(item.data.get("position_source_name", ""))
            position_code = code_by_source.get(
                ExcelImportParser._source_key(source_name)
            )
            if position_code is None:
                parsed.issues.append(
                    ParseIssue(
                        sheet=item.sheet,
                        row=item.row,
                        code="POSITION_SOURCE_NOT_RESOLVED",
                        message="岗位来源无法解析，请修正 Position Pool 后重试。",
                    )
                )
                continue
            item.data["position_code"] = position_code

    def _build_preview_payload(self, parsed: ParsedWorkbook) -> dict[str, object]:
        rows: list[dict[str, object]] = [
            self._preview_row(
                issue.sheet,
                issue.row,
                "WORKBOOK",
                issue.entity_key,
                "ERROR",
                {},
                issue.code,
                issue.message,
            )
            for issue in parsed.issues
        ]
        position_operations: list[dict[str, object]] = []
        talent_operations: list[dict[str, object]] = []
        nomination_operations: list[dict[str, object]] = []

        codes = {
            str(item.data["position_code"])
            for item in parsed.positions
            if "position_code" in item.data
        }
        codes.update(
            str(item.data["position_code"])
            for item in parsed.details
            if "position_code" in item.data
        )
        codes.update(str(item.data["position_code"]) for item in parsed.incumbents)
        existing_positions = {
            position.position_code.upper(): position
            for position in self.session.scalars(
                select(Position).where(func.upper(Position.position_code).in_(codes))
            ).all()
        } if codes else {}

        seen_position_codes: set[str] = set()
        for item in parsed.positions:
            if "position_code" not in item.data:
                continue
            code = str(item.data["position_code"])
            if code in seen_position_codes:
                rows.append(self._error_row(item.sheet, item.row, "POSITION", code, "EXCEL_POSITION_DUPLICATE", "工作簿中岗位编码重复。"))
                continue
            seen_position_codes.add(code)
            action = "UPDATE" if code in existing_positions else "ADD"
            operation = self._operation(
                item.sheet,
                item.row,
                action,
                item.data,
                existing_positions[code].version if action == "UPDATE" else None,
                existing_positions[code].id if action == "UPDATE" else None,
            )
            position_operations.append(operation)
            rows.append(self._preview_row(item.sheet, item.row, "POSITION", code, action, item.data))

        refs = {
            str(item.data["talent_employee_ref"])
            for item in parsed.details
            if "talent_employee_ref" in item.data
        }
        refs.update(
            str(item.data["talent_employee_ref"])
            for item in parsed.talents
        )
        refs.update(
            str(item.data["incumbent_employee_ref"])
            for item in parsed.positions
            if "incumbent_employee_ref" in item.data
        )
        refs.update(
            str(item.data["talent_employee_ref"])
            for item in parsed.incumbents
        )
        existing_talents = {
            talent.employee_ref.upper(): talent
            for talent in self.session.scalars(
                select(Talent).where(
                    Talent.employee_ref.is_not(None),
                    func.upper(Talent.employee_ref).in_(refs),
                )
            ).all()
            if talent.employee_ref is not None
        } if refs else {}

        existing_assessments = {
            assessment.talent_id: assessment
            for assessment in self.session.scalars(
                select(TalentAssessment).where(
                    TalentAssessment.talent_id.in_(
                        [talent.id for talent in existing_talents.values()]
                    )
                )
            ).all()
        } if existing_talents else {}

        existing_nomination_map = self._existing_nomination_map(codes)
        seen_talent_data: dict[str, dict[str, object]] = {}
        seen_nomination_keys: set[tuple[str, str, str, str]] = set()
        position_data_by_code = {
            str(operation["data"]["position_code"]): operation["data"]
            for operation in position_operations
        }
        successor_pool_refs = {
            str(item.data["talent_employee_ref"])
            for item in parsed.talents
        }

        for item in parsed.talents:
            data = item.data
            employee_ref = str(data["talent_employee_ref"])
            talent_data = self._talent_data(data, employee_ref)
            existing_talent = existing_talents.get(employee_ref)
            if existing_talent is None and not talent_data.get("display_name"):
                rows.append(
                    self._error_row(
                        item.sheet, item.row, "TALENT", employee_ref,
                        "TALENT_NAME_REQUIRED",
                        "新增人才必须提供 Name。",
                    )
                )
                continue
            if employee_ref in seen_talent_data:
                if self._has_conflicting_values(
                    seen_talent_data[employee_ref], talent_data
                ):
                    rows.append(
                        self._preview_row(
                            item.sheet, item.row, "TALENT", employee_ref,
                            "CONFLICT", talent_data, "TALENT_DATA_CONFLICT",
                            "同一人才标识在工作簿中包含冲突字段。",
                        )
                    )
                    continue
                seen_talent_data[employee_ref].update(talent_data)
                continue
            seen_talent_data[employee_ref] = talent_data
            talent_action = "UPDATE" if existing_talent is not None else "ADD"
            talent_operation = self._operation(
                item.sheet,
                item.row,
                talent_action,
                talent_data,
                existing_talent.version if existing_talent is not None else None,
                existing_talent.id if existing_talent is not None else None,
            )
            existing_assessment = (
                existing_assessments.get(existing_talent.id)
                if existing_talent is not None
                else None
            )
            talent_operation["expected_assessment_version"] = (
                existing_assessment.version if existing_assessment is not None else 0
            )
            talent_operation["expected_assessment_entity_id"] = (
                str(existing_assessment.talent_id)
                if existing_assessment is not None
                else None
            )
            talent_operations.append(talent_operation)
            rows.append(
                self._preview_row(
                    item.sheet, item.row, "TALENT", employee_ref,
                    talent_action, talent_data,
                )
            )

        for item in parsed.incumbents:
            data = item.data
            position_code = str(data["position_code"])
            if position_code not in existing_positions and position_code not in seen_position_codes:
                rows.append(self._error_row(item.sheet, item.row, "TALENT", position_code, "IMPORT_POSITION_NOT_FOUND", "岗位不在数据库或 overview 工作表中。"))
                continue
            employee_ref = str(data["talent_employee_ref"])
            talent_data = self._talent_data(data, employee_ref)
            position_data = position_data_by_code.get(position_code)
            if position_data and "function_name" in position_data:
                talent_data.setdefault("function_name", position_data["function_name"])
            existing_talent = existing_talents.get(employee_ref)
            if existing_talent is None and not talent_data.get("display_name"):
                rows.append(self._error_row(item.sheet, item.row, "TALENT", employee_ref, "TALENT_NAME_REQUIRED", "新增人才必须提供 Incumbent。"))
                continue
            if employee_ref in seen_talent_data:
                if self._has_conflicting_values(seen_talent_data[employee_ref], talent_data):
                    rows.append(self._preview_row(item.sheet, item.row, "TALENT", employee_ref, "CONFLICT", talent_data, "TALENT_DATA_CONFLICT", "同一人才标识在工作簿中包含冲突字段。"))
                    continue
                seen_talent_data[employee_ref].update(talent_data)
                continue
            seen_talent_data[employee_ref] = talent_data
            talent_action = "UPDATE" if existing_talent is not None else "ADD"
            talent_operation = self._operation(
                item.sheet,
                item.row,
                talent_action,
                talent_data,
                existing_talent.version if existing_talent is not None else None,
                existing_talent.id if existing_talent is not None else None,
            )
            existing_assessment = (
                existing_assessments.get(existing_talent.id)
                if existing_talent is not None
                else None
            )
            talent_operation["expected_assessment_version"] = (
                existing_assessment.version if existing_assessment is not None else 0
            )
            talent_operation["expected_assessment_entity_id"] = (
                str(existing_assessment.talent_id)
                if existing_assessment is not None
                else None
            )
            talent_operations.append(talent_operation)
            rows.append(self._preview_row(item.sheet, item.row, "TALENT", employee_ref, talent_action, talent_data))

        for item in parsed.details:
            data = item.data
            if "position_code" not in data:
                continue
            position_code = str(data["position_code"])
            if position_code not in existing_positions and position_code not in seen_position_codes:
                rows.append(self._error_row(item.sheet, item.row, "NOMINATION", position_code, "IMPORT_POSITION_NOT_FOUND", "岗位不在数据库或 overview 工作表中。"))
                continue
            source_type = str(data["source_type"])
            readiness = str(data["readiness"])
            if source_type == "DROPDOWN":
                employee_ref = data.get("talent_employee_ref")
                if employee_ref is None:
                    talent_name = str(data.get("talent_name", "name-only"))
                    rows.append(self._preview_row(item.sheet, item.row, "TALENT", talent_name, "CONFLICT", data, "TALENT_NAME_ONLY_CONFLICT", "仅姓名不能自动匹配人才，需要人工解决冲突。"))
                    continue
                employee_ref = str(employee_ref)
                talent_data = self._talent_data(data, employee_ref)
                if employee_ref in successor_pool_refs:
                    # Successor Pool 是 Talent Card 的数据源；SPL Overview
                    # 的 Cross-function 仅属于当前岗位提名。
                    talent_data.pop("cross_function", None)
                existing_talent = existing_talents.get(employee_ref)
                if existing_talent is None and not talent_data.get("display_name"):
                    rows.append(self._error_row(item.sheet, item.row, "TALENT", employee_ref, "TALENT_NAME_REQUIRED", "新增人才必须提供 talent_name。"))
                    continue
                if employee_ref in seen_talent_data:
                    if self._has_conflicting_values(seen_talent_data[employee_ref], talent_data):
                        rows.append(self._preview_row(item.sheet, item.row, "TALENT", employee_ref, "CONFLICT", talent_data, "TALENT_DATA_CONFLICT", "同一人才标识在工作簿中包含冲突字段。"))
                        continue
                    seen_talent_data[employee_ref].update(talent_data)
                else:
                    seen_talent_data[employee_ref] = talent_data
                    talent_action = "UPDATE" if existing_talent is not None else "ADD"
                    talent_operation = self._operation(
                        item.sheet,
                        item.row,
                        talent_action,
                        talent_data,
                        existing_talent.version if existing_talent is not None else None,
                        existing_talent.id if existing_talent is not None else None,
                    )
                    existing_assessment = (
                        existing_assessments.get(existing_talent.id)
                        if existing_talent is not None
                        else None
                    )
                    talent_operation["expected_assessment_version"] = (
                        existing_assessment.version
                        if existing_assessment is not None
                        else 0
                    )
                    talent_operation["expected_assessment_entity_id"] = (
                        str(existing_assessment.talent_id)
                        if existing_assessment is not None
                        else None
                    )
                    talent_operations.append(talent_operation)
                    rows.append(self._preview_row(item.sheet, item.row, "TALENT", employee_ref, talent_action, talent_data))

                key = (position_code, "DROPDOWN", employee_ref, readiness)
            else:
                manual_input = str(data["manual_input"])
                key = (position_code, "MANUAL", manual_input.casefold(), readiness)

            if key in seen_nomination_keys:
                rows.append(self._error_row(item.sheet, item.row, "NOMINATION", ":".join(key), "EXCEL_NOMINATION_DUPLICATE", "工作簿中提名行重复。"))
                continue
            seen_nomination_keys.add(key)
            action = "UPDATE" if key in existing_nomination_map else "ADD"
            operation = self._operation(
                item.sheet,
                item.row,
                action,
                data,
                existing_nomination_map[key].version if action == "UPDATE" else None,
                existing_nomination_map[key].id if action == "UPDATE" else None,
            )
            nomination_operations.append(operation)
            rows.append(self._preview_row(item.sheet, item.row, "NOMINATION", ":".join(key), action, data))

        known_refs = set(existing_talents).union(seen_talent_data)
        for operation in position_operations:
            incumbent_ref = operation["data"].get("incumbent_employee_ref")
            if incumbent_ref and incumbent_ref not in known_refs:
                rows.append(self._preview_row(str(operation["sheet"]), int(operation["row"]), "POSITION", str(operation["data"]["position_code"]), "CONFLICT", operation["data"], "INCUMBENT_NOT_FOUND", "Incumbent 唯一标识无法匹配人才。"))

        add_count = sum(row["action"] == "ADD" for row in rows)
        update_count = sum(row["action"] == "UPDATE" for row in rows)
        conflict_count = sum(row["action"] == "CONFLICT" for row in rows)
        error_count = sum(row["action"] == "ERROR" for row in rows)
        return {
            "add_count": add_count,
            "update_count": update_count,
            "conflict_count": conflict_count,
            "error_count": error_count,
            "rows": rows,
            "positions": position_operations,
            "talents": talent_operations,
            "nominations": nomination_operations,
        }

    def _existing_nomination_map(
        self,
        position_codes: set[str],
    ) -> dict[tuple[str, str, str, str], Nomination]:
        if not position_codes:
            return {}
        statement = (
            select(Nomination, Position.position_code, Talent.employee_ref)
            .join(Position, Position.id == Nomination.position_id)
            .outerjoin(Talent, Talent.id == Nomination.talent_id)
            .where(
                func.upper(Position.position_code).in_(position_codes),
                Nomination.is_deleted.is_(False),
            )
        )
        result: dict[tuple[str, str, str, str], Nomination] = {}
        for nomination, position_code, employee_ref in self.session.execute(statement):
            if nomination.source_type == NominationSource.DROPDOWN and employee_ref:
                identity = employee_ref.upper()
                source = "DROPDOWN"
            else:
                identity = (nomination.manual_input or "").casefold()
                source = "MANUAL"
            result[(position_code.upper(), source, identity, nomination.readiness.value)] = nomination
        return result

    def _apply_positions(
        self,
        batch: ImportBatch,
        operations: list[dict[str, object]],
    ) -> tuple[dict[str, Position], dict[str, dict[str, object]]]:
        result: dict[str, Position] = {}
        before_snapshots: dict[str, dict[str, object]] = {}
        for operation in operations:
            data = operation["data"]
            code = str(data["position_code"])
            position = self.session.scalar(
                select(Position).where(func.upper(Position.position_code) == code).with_for_update()
            )
            self._validate_expected_state(operation, position, "岗位")
            before = (
                {}
                if position is None
                else AuditService.snapshot(position, POSITION_AUDIT_FIELDS)
            )
            if position is None:
                position = Position(position_code=code, division=str(data["division"]))
                self.session.add(position)
            else:
                self._validate_import_version(operation, position)
                position.version += 1
            for field_name in (
                "position_name",
                "position_level",
                "division",
                "function_name",
                "location",
                "vacancy_risk",
                "vacancy_triggers",
                "estimated_timeline",
                "incumbent_name_snapshot",
            ):
                source_name = "incumbent_name" if field_name == "incumbent_name_snapshot" else field_name
                if source_name in data:
                    setattr(position, field_name, data[source_name])
            self.session.flush()
            result[code] = position
            before_snapshots[code] = before
            self._add_source(batch, operation, "POSITION", position.id)
        return result, before_snapshots

    def _apply_talents(
        self,
        batch: ImportBatch,
        operations: list[dict[str, object]],
        request_id: str,
    ) -> dict[str, Talent]:
        result: dict[str, Talent] = {}
        for operation in operations:
            data = operation["data"]
            employee_ref = str(data["employee_ref"])
            talent = self.session.scalar(
                select(Talent).where(func.upper(Talent.employee_ref) == employee_ref).with_for_update()
            )
            self._validate_expected_state(operation, talent, "人才")
            audit = AuditService(self.session)
            before = (
                {}
                if talent is None
                else audit.snapshot(talent, TALENT_AUDIT_FIELDS)
            )
            if talent is None:
                talent = Talent(
                    employee_ref=employee_ref,
                    display_name=str(data["display_name"]),
                )
                self.session.add(talent)
                self.session.flush()
            else:
                self._validate_import_version(operation, talent)
                talent.version += 1
            for field_name in (
                "display_name",
                "age",
                "successor_no",
                "org_unit",
                "grade",
                "division",
                "function_name",
                "location",
                "performance",
                "tp_info",
                "tp_year",
                "retirement_countdown",
                "tenure_count",
                "is_unstable",
                "key_to_retain",
                "performance_check",
                "tenure_check",
                "retirement_check",
                "career_element_check",
                "working_history",
                "position_nomination",
                "readiness_recommendation",
            ):
                if field_name in data:
                    setattr(talent, field_name, data[field_name])
            if "current_position_since" in data:
                value = data.get("current_position_since")
                talent.current_position_since = (
                    date.fromisoformat(str(value)) if value else None
                )
            assessment_fields = (
                "cross_division",
                "cross_function",
                "international_experience",
                "leadership_experience",
                "project_experience",
                "movement_notes",
                "competency_leadership",
                "potential_willingness",
            )
            assessment_data = {
                field_name: data[field_name]
                for field_name in assessment_fields
                if field_name in data
            }
            if assessment_data:
                assessment = self.session.scalar(
                    select(TalentAssessment)
                    .where(TalentAssessment.talent_id == talent.id)
                    .with_for_update()
                )
                self._validate_assessment_import_version(operation, assessment)
                if assessment is None:
                    assessment = TalentAssessment(
                        talent_id=talent.id,
                        version=1,
                        updated_by=batch.created_by,
                    )
                    self.session.add(assessment)
                else:
                    assessment.version += 1
                    assessment.updated_by = batch.created_by
                for field_name, field_value in assessment_data.items():
                    setattr(assessment, field_name, field_value)
            self.session.flush()
            audit.record(
                "TALENT",
                talent.id,
                str(operation["action"]),
                batch.created_by,
                request_id,
                before,
                audit.snapshot(talent, TALENT_AUDIT_FIELDS),
            )
            result[employee_ref] = talent
            self._add_source(batch, operation, "TALENT", talent.id)
        return result

    def _apply_incumbents(
        self,
        operations: list[dict[str, object]],
        positions: dict[str, Position],
        talents: dict[str, Talent],
    ) -> None:
        talents_by_name: dict[str, list[Talent]] = {}
        for talent in self.session.scalars(
            select(Talent).where(Talent.display_name.is_not(None))
        ).all():
            key = self._person_name_key(talent.display_name)
            if not key:
                continue
            talents_by_name.setdefault(key, []).append(talent)

        for operation in operations:
            data = operation["data"]
            position = positions[str(data["position_code"])]
            employee_ref = data.get("incumbent_employee_ref")
            if employee_ref:
                employee_ref = str(employee_ref)
                talent = talents.get(employee_ref)
                if talent is None:
                    talent = self.session.scalar(
                        select(Talent).where(
                            func.upper(Talent.employee_ref) == employee_ref
                        )
                    )
                if talent is None:
                    raise DomainConflict(
                        "IMPORT_PREVIEW_STALE",
                        "Incumbent 人才已不存在，请重新预览。",
                    )
                position.incumbent_talent_id = talent.id
                continue

            if "incumbent_name" in data:
                incumbent_name = data.get("incumbent_name")
                candidates = talents_by_name.get(
                    self._person_name_key(incumbent_name),
                    [],
                )
                successor_candidates = [
                    candidate
                    for candidate in candidates
                    if candidate.successor_no is not None
                ]
                matched = (
                    candidates[0]
                    if len(candidates) == 1
                    else successor_candidates[0]
                    if len(successor_candidates) == 1
                    else None
                )
                position.incumbent_talent_id = matched.id if matched is not None else None


    @staticmethod
    def _person_name_key(value: object) -> str:
        if not isinstance(value, str):
            return ""
        normalized = " ".join(value.strip().casefold().split())
        return re.sub(r"^(?:mr|mrs|ms|miss|dr)\.?\s+", "", normalized)

    def _record_position_audits(
        self,
        batch: ImportBatch,
        operations: list[dict[str, object]],
        positions: dict[str, Position],
        before_snapshots: dict[str, dict[str, object]],
        request_id: str,
    ) -> None:
        self.session.flush()
        audit = AuditService(self.session)
        for operation in operations:
            code = str(operation["data"]["position_code"])
            position = positions[code]
            audit.record(
                "POSITION",
                position.id,
                str(operation["action"]),
                batch.created_by,
                request_id,
                before_snapshots[code],
                audit.snapshot(position, POSITION_AUDIT_FIELDS),
            )

    def _apply_nominations(
        self,
        batch: ImportBatch,
        operations: list[dict[str, object]],
        positions: dict[str, Position],
        talents: dict[str, Talent],
        request_id: str,
    ) -> int:
        count = 0
        for operation in operations:
            data = operation["data"]
            position_code = str(data["position_code"])
            position = positions.get(position_code)
            if position is None:
                position = self.session.scalar(
                    select(Position).where(func.upper(Position.position_code) == position_code)
                )
            if position is None:
                raise DomainConflict("IMPORT_PREVIEW_STALE", "岗位已不存在，请重新预览。")
            readiness = ReadinessLevel(str(data["readiness"]))
            source_type = NominationSource(str(data["source_type"]))
            talent: Talent | None = None
            if source_type == NominationSource.DROPDOWN:
                employee_ref = str(data["talent_employee_ref"])
                talent = talents.get(employee_ref)
                if talent is None:
                    talent = self.session.scalar(
                        select(Talent).where(func.upper(Talent.employee_ref) == employee_ref)
                    )
                if talent is None:
                    raise DomainConflict("IMPORT_PREVIEW_STALE", "人才已不存在，请重新预览。")
                nomination = self.session.scalar(
                    select(Nomination).where(
                        Nomination.position_id == position.id,
                        Nomination.talent_id == talent.id,
                        Nomination.readiness == readiness,
                        Nomination.is_deleted.is_(False),
                    ).with_for_update()
                )
            else:
                nomination = self.session.scalar(
                    select(Nomination).where(
                        Nomination.position_id == position.id,
                        Nomination.source_type == NominationSource.MANUAL,
                        func.lower(Nomination.manual_input) == str(data["manual_input"]).lower(),
                        Nomination.readiness == readiness,
                        Nomination.is_deleted.is_(False),
                    ).with_for_update()
                )
            self._validate_expected_state(operation, nomination, "提名")
            audit = AuditService(self.session)
            before = (
                {}
                if nomination is None
                else audit.snapshot(nomination, NOMINATION_AUDIT_FIELDS)
            )
            if nomination is None:
                if talent is not None:
                    RuleService(self.session).lock_active_talent(talent.id)
                nomination = Nomination(
                    position_id=position.id,
                    talent_id=talent.id if talent else None,
                    readiness=readiness,
                    source_type=source_type,
                    manual_input=data.get("manual_input"),
                    created_by=batch.created_by,
                    updated_by=batch.created_by,
                )
                self.session.add(nomination)
            else:
                self._validate_import_version(operation, nomination)
                nomination.version += 1
            nomination.cross_gb = bool(data.get("cross_gb", False))
            nomination.cross_function = bool(data.get("cross_function", False))
            nomination.nomination_note = data.get("nomination_note")
            nomination.position_mapping = data.get("position_mapping")
            nomination.movement_year = data.get("movement_year")
            if "sort_order" in data:
                nomination.sort_order = int(data["sort_order"])
            nomination.updated_by = batch.created_by
            self.session.flush()
            audit.record(
                "NOMINATION",
                nomination.id,
                str(operation["action"]),
                batch.created_by,
                request_id,
                before,
                audit.snapshot(nomination, NOMINATION_AUDIT_FIELDS),
            )
            self._add_source(batch, operation, "NOMINATION", nomination.id)
            count += 1
        return count

    def _add_source(
        self,
        batch: ImportBatch,
        operation: dict[str, object],
        entity_type: str,
        entity_id: UUID,
    ) -> None:
        self.session.add(
            ImportRowSource(
                batch_id=batch.id,
                sheet_name=str(operation["sheet"]),
                source_row=int(operation["row"]),
                entity_type=entity_type,
                entity_id=entity_id,
                action=str(operation["action"]),
            )
        )

    @staticmethod
    def _validate_expected_state(
        operation: dict[str, object],
        entity: object | None,
        label: str,
    ) -> None:
        if operation["action"] == "ADD" and entity is not None:
            raise DomainConflict("IMPORT_PREVIEW_STALE", f"{label}状态已变化，请重新预览。")
        if operation["action"] == "UPDATE" and entity is None:
            raise DomainConflict("IMPORT_PREVIEW_STALE", f"{label}状态已变化，请重新预览。")

    @staticmethod
    def _talent_data(data: dict[str, object], employee_ref: str) -> dict[str, object]:
        result: dict[str, object] = {"employee_ref": employee_ref}
        mapping = {
            "talent_name": "display_name",
            "age": "age",
            "successor_no": "successor_no",
            "org_unit": "org_unit",
            "talent_division": "division",
            "talent_function": "function_name",
            "talent_location": "location",
            "current_position_since": "current_position_since",
            "grade": "grade",
            "performance": "performance",
            "tp_info": "tp_info",
            "tp_year": "tp_year",
            "retirement_countdown": "retirement_countdown",
            "tenure_count": "tenure_count",
            "is_unstable": "is_unstable",
            "key_to_retain": "key_to_retain",
            "performance_check": "performance_check",
            "tenure_check": "tenure_check",
            "retirement_check": "retirement_check",
            "career_element_check": "career_element_check",
            "working_history": "working_history",
            "position_nomination": "position_nomination",
            "readiness_recommendation": "readiness_recommendation",
            "cross_division": "cross_division",
            "cross_function": "cross_function",
            "international_experience": "international_experience",
            "leadership_experience": "leadership_experience",
            "project_experience": "project_experience",
            "movement_notes": "movement_notes",
            "competency_leadership": "competency_leadership",
            "potential_willingness": "potential_willingness",
        }
        for source, target in mapping.items():
            if source in data:
                result[target] = data[source]
        return result

    @staticmethod
    def _has_conflicting_values(
        existing: dict[str, object],
        incoming: dict[str, object],
    ) -> bool:
        return any(
            key in existing and existing[key] != value
            for key, value in incoming.items()
            if key != "employee_ref"
        )

    @staticmethod
    def _operation(
        sheet: str,
        row: int,
        action: str,
        data: dict[str, object],
        expected_version: int | None = None,
        expected_entity_id: UUID | None = None,
    ) -> dict[str, object]:
        return {
            "sheet": sheet,
            "row": row,
            "action": action,
            "data": data,
            "expected_version": expected_version,
            "expected_entity_id": (
                str(expected_entity_id) if expected_entity_id is not None else None
            ),
        }

    @staticmethod
    def _validate_import_version(
        operation: dict[str, object],
        entity: object,
    ) -> None:
        expected = operation.get("expected_version")
        expected_entity_id = operation.get("expected_entity_id")
        if expected is None or expected_entity_id is None:
            raise DomainConflict("IMPORT_PREVIEW_STALE", "预览缺少实体版本，请重新预览。")
        if str(getattr(entity, "id")) != str(expected_entity_id):
            raise DomainConflict(
                "VERSION_CONFLICT",
                "数据已被其他编辑者替换，请刷新后重试。",
                {
                    "latest": {
                        "id": str(getattr(entity, "id")),
                        "version": int(getattr(entity, "version")),
                    }
                },
            )
        AuditService.ensure_version(entity, int(expected))

    @staticmethod
    def _validate_assessment_import_version(
        operation: dict[str, object],
        assessment: TalentAssessment | None,
    ) -> None:
        expected = operation.get("expected_assessment_version")
        expected_entity_id = operation.get("expected_assessment_entity_id")
        if expected is None:
            raise DomainConflict("IMPORT_PREVIEW_STALE", "预览缺少评估版本，请重新预览。")
        if assessment is None:
            if int(expected) == 0 and expected_entity_id is None:
                return
            raise DomainConflict("VERSION_CONFLICT", "人员评估已被其他编辑者更新，请刷新后重试。", {"latest": {"version": 0}})
        if expected_entity_id is None or str(assessment.talent_id) != str(expected_entity_id):
            raise DomainConflict(
                "VERSION_CONFLICT",
                "人员评估已被其他编辑者更新，请刷新后重试。",
                {"latest": {"id": str(assessment.talent_id), "version": assessment.version}},
            )
        AuditService.ensure_version(assessment, int(expected))

    @staticmethod
    def _preview_row(
        sheet: str,
        row: int,
        entity_type: str,
        entity_key: str,
        action: str,
        normalized: dict[str, object],
        code: str | None = None,
        message: str | None = None,
    ) -> dict[str, object]:
        return {
            "sheet": sheet,
            "row": row,
            "entity_type": entity_type,
            "entity_key": entity_key,
            "action": action,
            "code": code,
            "message": message,
            "normalized": normalized,
        }

    def _error_row(
        self,
        sheet: str,
        row: int,
        entity_type: str,
        entity_key: str,
        code: str,
        message: str,
    ) -> dict[str, object]:
        return self._preview_row(
            sheet,
            row,
            entity_type,
            entity_key,
            "ERROR",
            {},
            code,
            message,
        )

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _excel_safe(value: object) -> object:
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
            return f"'{value}"
        return value

    @staticmethod
    def _excel_boolean(value: bool | None) -> str | None:
        if value is None:
            return None
        return "Y" if value else "N"

    @staticmethod
    def _excel_check(value: bool | None) -> str | None:
        if value is None:
            return None
        return "Meet" if value else "Not Meet"

    @staticmethod
    def _meeting_readiness_label(
        value: ReadinessLevel | str | None,
    ) -> str | None:
        if value is None:
            return None
        try:
            readiness = ReadinessLevel(value)
        except ValueError:
            return str(value)
        return MEETING_READINESS_LABELS[readiness]

    @staticmethod
    def _format_export_sheet(sheet: Worksheet) -> None:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        fill = PatternFill(fill_type="solid", fgColor="4472C4")
        font = Font(color="FFFFFF", bold=True)
        for cell in sheet[1]:
            cell.fill = fill
            cell.font = font
        for column_index, cells in enumerate(sheet.iter_cols(), start=1):
            width = min(
                max(
                    (
                        len(str(cell.value))
                        for cell in cells
                        if cell.value is not None
                    ),
                    default=0,
                )
                + 2,
                50,
            )
            sheet.column_dimensions[get_column_letter(column_index)].width = width
