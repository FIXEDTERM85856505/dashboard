from uuid import UUID, uuid4

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.domain_errors import (
    DomainConflict,
    DomainForbidden,
    DomainNotFound,
    translate_integrity_error,
)
from app.models.calibration_result import CalibrationResult
from app.models.calibration_readiness_tracking import CalibrationReadinessTracking
from app.models.enums import ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.models.talent_assessment import TalentAssessment
from app.schemas.calibration import (
    AssessmentData,
    AssessmentRead,
    CalibrationDetailRead,
    CalibrationDraftData,
    CalibrationDraftRead,
    CalibrationLifecycleRequest,
    CalibrationNomination,
    CalibrationReadinessTrackingData,
    CalibrationPosition,
    empty_readiness_tracking,
    CalibrationTalent,
    TalentCardNomination,
    TalentCardPositionData,
    TalentCardSaveData,
    TalentCardTalentData,
)
from app.services.rule_service import RuleService
from app.services.audit_service import AuditService


ASSESSMENT_AUDIT_FIELDS = (
    "competency_leadership",
    "potential_willingness",
    "mobility_check",
    "cross_division",
    "cross_function",
    "international_experience",
    "leadership_experience",
    "project_experience",
    "movement_notes",
    "version",
)
CALIBRATION_AUDIT_FIELDS = (
    "position_id",
    "talent_id",
    "calibration_year",
    "ready_now_result",
    "ready_2_3_result",
    "ready_3_5_result",
    "development_action",
    "meeting_status",
    "version",
)
TALENT_PROFILE_AUDIT_FIELDS = (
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
    "version",
)
POSITION_PROFILE_AUDIT_FIELDS = (
    "position_name",
    "position_level",
    "division",
    "function_name",
    "location",
    "span_of_control",
    "version",
)
NOMINATION_NOTE_AUDIT_FIELDS = (
    "nomination_note",
    "version",
)
TRACKING_AUDIT_FIELDS = (
    "readiness",
    "nomination_id",
    "next_step_development",
    "cross_gb",
    "cross_function",
    "position_mapping_id",
    "position_mapping",
    "movement_year",
    "follow_up_action",
    "responsible",
    "tracking_time",
)


class CalibrationService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_detail(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
        authorized_position_ids: frozenset[UUID] | None = None,
    ) -> CalibrationDetailRead:
        position, talent, nominations = self._get_context(position_id, talent_id)
        assessment = self.session.get(TalentAssessment, talent_id)
        result = self._get_result(position_id, talent_id, year)
        return self._detail_read(
            position,
            talent,
            nominations,
            assessment,
            result,
            year,
            authorized_position_ids,
        )

    def get_incumbent_card(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
        authorized_position_ids: frozenset[UUID] | None = None,
    ) -> CalibrationDetailRead:
        position, talent, nominations = self._get_incumbent_context(
            position_id, talent_id
        )
        assessment = self.session.get(TalentAssessment, talent_id)
        result = self._get_result(position_id, talent_id, year)
        return self._detail_read(
            position,
            talent,
            nominations,
            assessment,
            result,
            year,
            authorized_position_ids,
        )

    def get_successor_pool_card(
        self,
        talent_id: UUID,
        year: int,
    ) -> CalibrationDetailRead:
        talent = self.session.scalar(
            select(Talent).where(
                Talent.id == talent_id,
                Talent.is_active.is_(True),
                Talent.successor_no.is_not(None),
            )
        )
        if talent is None:
            raise DomainNotFound("TALENT_NOT_FOUND", "Successor Pool 人才不存在。")
        position_nomination = talent.position_nomination or "N/A"
        position = Position(
            id=uuid4(),
            position_code=position_nomination,
            position_name=position_nomination,
            division=talent.division or "—",
            function_name=talent.function_name,
            location=talent.location,
            version=1,
        )
        detail = self._detail_read(
            position,
            talent,
            [],
            self.session.get(TalentAssessment, talent_id),
            None,
            year,
        )
        detail.talent.local_id = talent.employee_ref
        return detail

    def save_incumbent_card(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
        payload: TalentCardSaveData,
        actor: str,
        request_id: str,
        authorized_position_ids: frozenset[UUID] | None = None,
    ) -> CalibrationDetailRead:
        try:
            position, talent, _ = self._get_incumbent_context(
                position_id, talent_id, for_update=True
            )
            self._ensure_shared_talent_write_access(
                talent_id, authorized_position_ids
            )
            audit = AuditService(self.session)
            if payload.talent is not None:
                self._save_talent_profile(
                    talent, payload.talent, audit, actor, request_id
                )
            if payload.position is not None:
                self._save_position_profile(
                    position, payload.position, audit, actor, request_id
                )
            if payload.assessment is not None:
                self._save_assessment_in_transaction(
                    talent_id, payload.assessment, audit, actor, request_id
                )
            if payload.meeting_result is not None:
                self._save_draft_in_transaction(
                    position_id,
                    talent_id,
                    year,
                    payload.meeting_result,
                    audit,
                    actor,
                    request_id,
                    authorized_position_ids,
                )
            self._commit()
        except Exception:
            self.session.rollback()
            raise
        return self.get_incumbent_card(
            position_id,
            talent_id,
            year,
            authorized_position_ids,
        )

    def save_successor_pool_card(
        self,
        talent_id: UUID,
        year: int,
        payload: TalentCardSaveData,
        actor: str,
        request_id: str,
    ) -> CalibrationDetailRead:
        try:
            talent = self.session.scalar(
                select(Talent)
                .where(
                    Talent.id == talent_id,
                    Talent.is_active.is_(True),
                    Talent.successor_no.is_not(None),
                )
                .with_for_update()
            )
            if talent is None:
                raise DomainNotFound("TALENT_NOT_FOUND", "Successor Pool 人才不存在。")
            audit = AuditService(self.session)
            if payload.talent is not None:
                self._save_talent_profile(
                    talent, payload.talent, audit, actor, request_id
                )
            if payload.assessment is not None:
                self._save_assessment_in_transaction(
                    talent_id, payload.assessment, audit, actor, request_id
                )
            if (
                payload.meeting_result is not None
                and payload.meeting_result.readiness_tracking is not None
            ):
                self._save_successor_pool_readiness_tracking(
                    talent_id,
                    year,
                    payload.meeting_result.readiness_tracking,
                    audit,
                    actor,
                    request_id,
                )
            self._commit()
        except Exception:
            self.session.rollback()
            raise
        return self.get_successor_pool_card(talent_id, year)

    def save_assessment(
        self,
        talent_id: UUID,
        payload: AssessmentData,
        actor: str,
        request_id: str,
        authorized_position_ids: frozenset[UUID] | None = None,
    ) -> AssessmentRead:
        talent = self._get_active_talent_for_update(
            talent_id, authorized_position_ids
        )
        self._ensure_shared_talent_write_access(
            talent.id, authorized_position_ids
        )
        assessment = self._save_assessment_in_transaction(
            talent_id, payload, AuditService(self.session), actor, request_id
        )
        self._commit()
        return self._assessment_read(assessment)

    def save_draft(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
        payload: CalibrationDraftData,
        actor: str,
        request_id: str,
        authorized_position_ids: frozenset[UUID] | None = None,
    ) -> CalibrationDraftRead:
        self._get_context(position_id, talent_id, for_update=True)
        result = self._save_draft_in_transaction(
            position_id,
            talent_id,
            year,
            payload,
            AuditService(self.session),
            actor,
            request_id,
            authorized_position_ids,
        )
        self._commit()
        return self._draft_read(result, year)

    def submit(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
        payload: CalibrationLifecycleRequest,
        actor: str,
        request_id: str,
    ) -> CalibrationDraftRead:
        self._get_context(position_id, talent_id, for_update=True)
        result = self._get_result(position_id, talent_id, year, for_update=True)
        if result is None:
            raise DomainNotFound("CALIBRATION_RESULT_NOT_FOUND", "校准结果尚未创建。")
        audit = AuditService(self.session)
        audit.ensure_version(result, payload.version)
        if result.meeting_status == "SUBMITTED":
            raise DomainConflict("CALIBRATION_ALREADY_SUBMITTED", "校准结果已经提交。")
        before = audit.snapshot(result, CALIBRATION_AUDIT_FIELDS)
        result.meeting_status = "SUBMITTED"
        result.version += 1
        result.updated_by = actor
        audit.record(
            "CALIBRATION_RESULT",
            result.id,
            "SUBMIT",
            actor,
            request_id,
            before,
            audit.snapshot(result, CALIBRATION_AUDIT_FIELDS),
        )
        self._commit()
        return self._draft_read(result, year)

    def reopen(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
        payload: CalibrationLifecycleRequest,
        actor: str,
        request_id: str,
    ) -> CalibrationDraftRead:
        self._get_context(position_id, talent_id, for_update=True)
        result = self._get_result(position_id, talent_id, year, for_update=True)
        if result is None:
            raise DomainNotFound("CALIBRATION_RESULT_NOT_FOUND", "校准结果尚未创建。")
        audit = AuditService(self.session)
        audit.ensure_version(result, payload.version)
        if result.meeting_status != "SUBMITTED":
            raise DomainConflict("CALIBRATION_NOT_SUBMITTED", "只有已提交结果可以重开。")
        before = audit.snapshot(result, CALIBRATION_AUDIT_FIELDS)
        result.meeting_status = "REOPENED"
        result.version += 1
        result.updated_by = actor
        audit.record(
            "CALIBRATION_RESULT",
            result.id,
            "REOPEN",
            actor,
            request_id,
            before,
            audit.snapshot(result, CALIBRATION_AUDIT_FIELDS),
        )
        self._commit()
        return self._draft_read(result, year)

    def _get_active_talent_for_update(
        self,
        talent_id: UUID,
        authorized_position_ids: frozenset[UUID] | None,
    ) -> Talent:
        talent = self.session.scalar(
            select(Talent)
            .where(Talent.id == talent_id, Talent.is_active.is_(True))
            .with_for_update()
        )
        if talent is not None:
            return talent
        if authorized_position_ids is not None:
            # 岗位编辑者不应通过响应差异探测全局人才是否存在。
            raise DomainForbidden(
                "POSITION_ACCESS_DENIED",
                "当前用户没有该人才所属岗位权限。",
            )
        raise DomainNotFound("TALENT_NOT_FOUND", "人才不存在。")

    def _ensure_shared_talent_write_access(
        self,
        talent_id: UUID,
        authorized_position_ids: frozenset[UUID] | None,
    ) -> None:
        if authorized_position_ids is None:
            return
        nominated_for_position = exists().where(
            Nomination.position_id == Position.id,
            Nomination.talent_id == talent_id,
            Nomination.is_deleted.is_(False),
        )
        affected_position_ids = frozenset(
            self.session.scalars(
                select(Position.id)
                .where(
                    Position.is_active.is_(True),
                    or_(
                        Position.incumbent_talent_id == talent_id,
                        nominated_for_position,
                    ),
                )
                .distinct()
            ).all()
        )
        # 共享资料会影响所有关联岗位，编辑者必须同时拥有全部有效岗位权限。
        if not affected_position_ids or not affected_position_ids.issubset(
            authorized_position_ids
        ):
            raise DomainForbidden(
                "POSITION_ACCESS_DENIED",
                "当前用户没有该人才所属岗位权限。",
            )

    def _save_talent_profile(
        self,
        talent: Talent,
        payload: TalentCardTalentData,
        audit: AuditService,
        actor: str,
        request_id: str,
    ) -> None:
        updates = payload.model_dump(exclude={"version"}, exclude_unset=True)
        if not updates:
            return
        audit.ensure_version(talent, payload.version)
        before = audit.snapshot(talent, TALENT_PROFILE_AUDIT_FIELDS)
        for field, value in updates.items():
            setattr(talent, field, value)
        talent.version += 1
        self.session.flush()
        audit.record(
            "TALENT",
            talent.id,
            "UPDATE",
            actor,
            request_id,
            before,
            audit.snapshot(talent, TALENT_PROFILE_AUDIT_FIELDS),
        )

    def _save_position_profile(
        self,
        position: Position,
        payload: TalentCardPositionData,
        audit: AuditService,
        actor: str,
        request_id: str,
    ) -> None:
        updates = payload.model_dump(exclude={"version"}, exclude_unset=True)
        if not updates:
            return
        audit.ensure_version(position, payload.version)
        before = audit.snapshot(position, POSITION_PROFILE_AUDIT_FIELDS)
        for field, value in updates.items():
            setattr(position, field, value)
        position.version += 1
        self.session.flush()
        audit.record(
            "POSITION",
            position.id,
            "UPDATE",
            actor,
            request_id,
            before,
            audit.snapshot(position, POSITION_PROFILE_AUDIT_FIELDS),
        )

    def _save_assessment_in_transaction(
        self,
        talent_id: UUID,
        payload: AssessmentData,
        audit: AuditService,
        actor: str,
        request_id: str,
    ) -> TalentAssessment:
        assessment = self.session.scalar(
            select(TalentAssessment)
            .where(TalentAssessment.talent_id == talent_id)
            .with_for_update()
        )
        if assessment is None:
            if payload.version != 0:
                raise DomainConflict(
                    "VERSION_CONFLICT",
                    "评估尚未创建，请刷新后重试。",
                    {"latest": {"id": str(talent_id), "version": 0}},
                )
            assessment = TalentAssessment(talent_id=talent_id, version=1)
            self.session.add(assessment)
            before: dict[str, object] = {}
            action = "CREATE"
        else:
            audit.ensure_version(assessment, payload.version)
            before = audit.snapshot(assessment, ASSESSMENT_AUDIT_FIELDS)
            assessment.version += 1
            action = "UPDATE"
        for field, value in payload.model_dump(exclude={"version"}).items():
            setattr(assessment, field, value)
        assessment.updated_by = actor
        self.session.flush()
        audit.record(
            "ASSESSMENT",
            talent_id,
            action,
            actor,
            request_id,
            before,
            audit.snapshot(assessment, ASSESSMENT_AUDIT_FIELDS),
        )
        return assessment

    def _save_draft_in_transaction(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
        payload: CalibrationDraftData,
        audit: AuditService,
        actor: str,
        request_id: str,
        authorized_position_ids: frozenset[UUID] | None = None,
    ) -> CalibrationResult:
        nominations_to_sync = (
            list(
                self.session.scalars(
                    select(Nomination)
                    .where(
                        Nomination.position_id == position_id,
                        Nomination.talent_id == talent_id,
                        Nomination.is_deleted.is_(False),
                    )
                    .order_by(Nomination.id)
                    .with_for_update()
                ).all()
            )
            if "development_action" in payload.model_fields_set
            else []
        )
        result = self._get_result(position_id, talent_id, year, for_update=True)
        if result is None:
            if payload.version != 0:
                raise DomainConflict(
                    "VERSION_CONFLICT",
                    "校准结果尚未创建，请刷新后重试。",
                    {"latest": {"version": 0, "meeting_status": "DRAFT"}},
                )
            result = CalibrationResult(
                position_id=position_id,
                talent_id=talent_id,
                calibration_year=year,
                version=1,
            )
            self.session.add(result)
            before: dict[str, object] = {}
            action = "CREATE"
        else:
            audit.ensure_version(result, payload.version)
            if result.meeting_status == "SUBMITTED":
                raise DomainConflict(
                    "CALIBRATION_SUBMITTED_READ_ONLY",
                    "校准结果已提交，重开前不能修改。",
                )
            before = audit.snapshot(result, CALIBRATION_AUDIT_FIELDS)
            result.version += 1
            action = "UPDATE"
        for field, value in payload.model_dump(exclude={"version", "readiness_tracking"}).items():
            setattr(result, field, value)
        if "development_action" in payload.model_fields_set:
            self._sync_nomination_notes(
                nominations_to_sync,
                payload.development_action,
                audit,
                actor,
                request_id,
            )
        result.updated_by = actor
        self.session.flush()
        if payload.readiness_tracking is not None:
            self._save_readiness_tracking(
                result,
                payload.readiness_tracking,
                audit,
                actor,
                request_id,
                authorized_position_ids,
            )
        audit.record(
            "CALIBRATION_RESULT",
            result.id,
            action,
            actor,
            request_id,
            before,
            audit.snapshot(result, CALIBRATION_AUDIT_FIELDS),
        )
        return result

    def _save_readiness_tracking(
        self,
        result: CalibrationResult,
        rows: list[CalibrationReadinessTrackingData],
        audit: AuditService,
        actor: str,
        request_id: str,
        authorized_position_ids: frozenset[UUID] | None,
    ) -> None:
        mapping_ids = frozenset(
            row.position_mapping_id
            for row in rows
            if row.position_mapping_id is not None
        )
        if authorized_position_ids is not None and not mapping_ids.issubset(
            authorized_position_ids
        ):
            raise DomainForbidden(
                "POSITION_ACCESS_DENIED",
                "当前用户没有 Position Mapping 岗位权限。",
            )
        if mapping_ids:
            active_mapping_ids = frozenset(
                self.session.scalars(
                    select(Position.id).where(
                        Position.id.in_(mapping_ids),
                        Position.is_active.is_(True),
                    )
                ).all()
            )
            if active_mapping_ids != mapping_ids:
                raise DomainNotFound(
                    "POSITION_MAPPING_NOT_FOUND",
                    "Position Mapping 岗位不存在或已停用。",
                )

        nomination_ids = frozenset(
            row.nomination_id for row in rows if row.nomination_id is not None
        )
        nominations_by_id = {
            nomination.id: nomination
            for nomination in self.session.scalars(
                select(Nomination).where(
                    Nomination.id.in_(nomination_ids),
                    Nomination.talent_id == result.talent_id,
                    Nomination.is_deleted.is_(False),
                )
            ).all()
        }
        if set(nominations_by_id) != set(nomination_ids):
            raise DomainNotFound(
                "TRACKING_NOMINATION_NOT_FOUND",
                "跟踪岗位不存在或已移除。",
            )
        if authorized_position_ids is not None and any(
            nomination.position_id not in authorized_position_ids
            for nomination in nominations_by_id.values()
        ):
            raise DomainForbidden(
                "POSITION_ACCESS_DENIED",
                "当前用户没有跟踪岗位权限。",
            )
        for row_payload in rows:
            nomination = nominations_by_id.get(row_payload.nomination_id)
            if nomination is not None and nomination.readiness != row_payload.readiness:
                raise DomainConflict(
                    "TRACKING_READINESS_MISMATCH",
                    "跟踪行的 Readiness 与岗位提名不一致。",
                )

        existing_rows = list(
            self.session.scalars(
                select(CalibrationReadinessTracking)
                .where(
                    CalibrationReadinessTracking.calibration_result_id == result.id
                )
                .with_for_update()
            ).all()
        )
        by_nomination = {
            row.nomination_id: row
            for row in existing_rows
            if row.nomination_id is not None
        }
        legacy_by_readiness = {
            row.readiness: row
            for row in existing_rows
            if row.nomination_id is None
        }
        retained_ids: set[UUID] = set()
        for row_payload in rows:
            row = (
                by_nomination.get(row_payload.nomination_id)
                if row_payload.nomination_id is not None
                else legacy_by_readiness.get(row_payload.readiness)
            )
            if row is None and row_payload.nomination_id is not None:
                row = legacy_by_readiness.pop(row_payload.readiness, None)
            if row is None:
                row = CalibrationReadinessTracking(
                    calibration_result_id=result.id,
                    readiness=row_payload.readiness,
                )
                self.session.add(row)
                before: dict[str, object] = {}
                action = "CREATE"
            else:
                before = audit.snapshot(row, TRACKING_AUDIT_FIELDS)
                action = "UPDATE"
            for field, value in row_payload.model_dump(
                exclude={"readiness"}
            ).items():
                setattr(row, field, value)
            row.readiness = row_payload.readiness
            row.updated_by = actor
            self.session.flush()
            retained_ids.add(row.id)
            audit.record(
                "CALIBRATION_READINESS_TRACKING",
                row.id,
                action,
                actor,
                request_id,
                before,
                audit.snapshot(row, TRACKING_AUDIT_FIELDS),
            )

        for row in existing_rows:
            if row.id in retained_ids:
                continue
            audit.record(
                "CALIBRATION_READINESS_TRACKING",
                row.id,
                "DELETE",
                actor,
                request_id,
                audit.snapshot(row, TRACKING_AUDIT_FIELDS),
                {},
            )
            self.session.delete(row)
        self.session.flush()
        self.session.expire(result, ["readiness_tracking"])

    def _save_successor_pool_readiness_tracking(
        self,
        talent_id: UUID,
        year: int,
        rows: list[CalibrationReadinessTrackingData],
        audit: AuditService,
        actor: str,
        request_id: str,
    ) -> None:
        if any(row.nomination_id is None for row in rows):
            raise DomainConflict(
                "TRACKING_NOMINATION_REQUIRED",
                "Successor Pool 跟踪行必须关联岗位提名。",
            )

        nomination_ids = {
            row.nomination_id for row in rows if row.nomination_id is not None
        }
        nominations = (
            list(
                self.session.scalars(
                    select(Nomination)
                    .join(Position, Nomination.position_id == Position.id)
                    .where(
                        Nomination.id.in_(nomination_ids),
                        Nomination.talent_id == talent_id,
                        Nomination.is_deleted.is_(False),
                        Position.is_active.is_(True),
                    )
                    .with_for_update()
                ).all()
            )
            if nomination_ids
            else []
        )
        nominations_by_id = {nomination.id: nomination for nomination in nominations}
        if set(nominations_by_id) != nomination_ids:
            raise DomainNotFound(
                "TRACKING_NOMINATION_NOT_FOUND",
                "跟踪岗位不存在、已移除或不属于当前人才。",
            )

        rows_by_position: dict[
            UUID, list[CalibrationReadinessTrackingData]
        ] = {}
        for row in rows:
            nomination = nominations_by_id[row.nomination_id]
            if nomination.readiness != row.readiness:
                raise DomainConflict(
                    "TRACKING_READINESS_MISMATCH",
                    "跟踪行的 Readiness 与岗位提名不一致。",
                )
            rows_by_position.setdefault(nomination.position_id, []).append(row)

        existing_results = list(
            self.session.scalars(
                select(CalibrationResult)
                .where(
                    CalibrationResult.talent_id == talent_id,
                    CalibrationResult.calibration_year == year,
                )
                .with_for_update()
            ).all()
        )
        results_by_position = {
            result.position_id: result for result in existing_results
        }
        managed_position_ids = set(rows_by_position)
        managed_position_ids.update(
            result.position_id
            for result in existing_results
            if result.readiness_tracking
        )

        for position_id in sorted(managed_position_ids, key=str):
            result = results_by_position.get(position_id)
            desired_rows = rows_by_position.get(position_id, [])
            if result is None:
                result = CalibrationResult(
                    position_id=position_id,
                    talent_id=talent_id,
                    calibration_year=year,
                    version=1,
                    updated_by=actor,
                )
                self.session.add(result)
                before: dict[str, object] = {}
                action = "CREATE"
            else:
                if result.meeting_status == "SUBMITTED":
                    raise DomainConflict(
                        "CALIBRATION_SUBMITTED_READ_ONLY",
                        "校准结果已提交，重开前不能修改。",
                    )
                before = audit.snapshot(result, CALIBRATION_AUDIT_FIELDS)
                result.version += 1
                result.updated_by = actor
                action = "UPDATE"
            self.session.flush()
            self._save_readiness_tracking(
                result,
                desired_rows,
                audit,
                actor,
                request_id,
                None,
            )
            audit.record(
                "CALIBRATION_RESULT",
                result.id,
                action,
                actor,
                request_id,
                before,
                audit.snapshot(result, CALIBRATION_AUDIT_FIELDS),
            )

    def _sync_nomination_notes(
        self,
        nominations: list[Nomination],
        development_action: str | None,
        audit: AuditService,
        actor: str,
        request_id: str,
    ) -> None:
        for nomination in nominations:
            if nomination.nomination_note == development_action:
                continue
            before = audit.snapshot(nomination, NOMINATION_NOTE_AUDIT_FIELDS)
            nomination.nomination_note = development_action
            nomination.updated_by = actor
            nomination.version += 1
            self.session.flush()
            audit.record(
                "NOMINATION",
                nomination.id,
                "UPDATE",
                actor,
                request_id,
                before,
                audit.snapshot(nomination, NOMINATION_NOTE_AUDIT_FIELDS),
            )

    def _get_incumbent_context(
        self,
        position_id: UUID,
        talent_id: UUID,
        for_update: bool = False,
    ) -> tuple[Position, Talent, list[Nomination]]:
        position_statement = select(Position).where(
            Position.id == position_id,
            Position.is_active.is_(True),
            or_(
                Position.incumbent_talent_id == talent_id,
                exists().where(
                    Nomination.position_id == Position.id,
                    Nomination.talent_id == talent_id,
                    Nomination.is_deleted.is_(False),
                ),
            ),
        )
        if for_update:
            position_statement = position_statement.with_for_update()
        position = self.session.scalar(position_statement)
        if position is None:
            raise DomainNotFound(
                "TALENT_CARD_CONTEXT_NOT_FOUND",
                "人才卡片上下文不存在。",
            )
        talent_statement = select(Talent).where(
            Talent.id == talent_id, Talent.is_active.is_(True)
        )
        if for_update:
            talent_statement = talent_statement.with_for_update()
        talent = self.session.scalar(talent_statement)
        if talent is None:
            raise DomainNotFound(
                "TALENT_CARD_CONTEXT_NOT_FOUND",
                "人才卡片上下文不存在。",
            )
        nominations = list(
            self.session.scalars(
                select(Nomination)
                .where(
                    Nomination.position_id == position_id,
                    Nomination.talent_id == talent_id,
                    Nomination.is_deleted.is_(False),
                )
                .order_by(Nomination.sort_order, Nomination.created_at)
            ).all()
        )
        return position, talent, nominations

    def _get_context(
        self,
        position_id: UUID,
        talent_id: UUID,
        for_update: bool = False,
    ) -> tuple[Position, Talent, list[Nomination]]:
        position_statement = select(Position).where(Position.id == position_id)
        if for_update:
            position_statement = position_statement.with_for_update()
        position = self.session.scalar(position_statement)
        if position is None or not position.is_active:
            raise DomainNotFound("POSITION_NOT_FOUND", "岗位不存在。")
        talent_statement = (
            select(Talent)
            .join(
                Nomination,
                Nomination.talent_id == Talent.id,
            )
            .where(
                Talent.id == talent_id,
                Talent.is_active.is_(True),
                Nomination.position_id == position_id,
                Nomination.is_deleted.is_(False),
            )
            .limit(1)
        )
        if for_update:
            talent_statement = talent_statement.with_for_update()
        talent = self.session.scalar(talent_statement)
        if talent is None:
            # 不区分人才不存在与未提名，避免泄露全局人才实体是否存在。
            raise DomainNotFound(
                "CALIBRATION_CONTEXT_NOT_FOUND",
                "校准上下文不存在。",
            )
        nominations = list(
            self.session.scalars(
                select(Nomination)
                .where(
                    Nomination.position_id == position_id,
                    Nomination.talent_id == talent_id,
                    Nomination.is_deleted.is_(False),
                )
                .order_by(Nomination.sort_order, Nomination.created_at)
            ).all()
        )
        if not nominations:
            raise DomainNotFound(
                "CALIBRATION_CONTEXT_NOT_FOUND",
                "校准上下文不存在。",
            )
        return position, talent, nominations

    def _get_result(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
        for_update: bool = False,
    ) -> CalibrationResult | None:
        statement = select(CalibrationResult).where(
                CalibrationResult.position_id == position_id,
                CalibrationResult.talent_id == talent_id,
                CalibrationResult.calibration_year == year,
            )
        if for_update:
            statement = statement.with_for_update()
        return self.session.scalar(statement)

    def _commit(self) -> None:
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise translate_integrity_error(error) from error

    def _detail_read(
        self,
        position: Position,
        talent: Talent,
        nominations: list[Nomination],
        assessment: TalentAssessment | None,
        result: CalibrationResult | None,
        year: int,
        authorized_position_ids: frozenset[UUID] | None = None,
    ) -> CalibrationDetailRead:
        talent_read = CalibrationTalent.model_validate(talent, from_attributes=True)
        talent_read.local_id = talent.employee_ref
        tracking_rows = self._readiness_tracking_for_talent(
            talent.id,
            year,
            authorized_position_ids,
        )
        return CalibrationDetailRead(
            position=CalibrationPosition.model_validate(position, from_attributes=True),
            talent=talent_read,
            nominations=[
                CalibrationNomination.model_validate(item, from_attributes=True)
                for item in nominations
            ],
            talent_nominations=self._talent_nominations(
                talent.id,
                authorized_position_ids,
            ),
            assessment=self._assessment_read(assessment),
            checks=RuleService(self.session).talent_checks(talent, nominations, assessment),
            meeting_result=self._draft_read(
                result,
                year,
                nominations,
                tracking_rows,
            ),
        )

    def _talent_nominations(
        self,
        talent_id: UUID,
        authorized_position_ids: frozenset[UUID] | None,
    ) -> list[TalentCardNomination]:
        statement = (
            select(Nomination, Position)
            .join(Position, Nomination.position_id == Position.id)
            .where(
                Nomination.talent_id == talent_id,
                Nomination.is_deleted.is_(False),
                Position.is_active.is_(True),
            )
            .order_by(Position.position_code, Nomination.readiness, Nomination.created_at)
        )
        if authorized_position_ids is not None:
            statement = statement.where(Position.id.in_(authorized_position_ids))
        return [
            TalentCardNomination(
                id=nomination.id,
                position_id=position.id,
                position_code=position.position_code,
                position_name=position.position_name,
                division=position.division,
                function_name=position.function_name,
                location=position.location,
                readiness=nomination.readiness,
                cross_gb=nomination.cross_gb,
                cross_function=nomination.cross_function,
                position_mapping=nomination.position_mapping,
                movement_year=nomination.movement_year,
                version=nomination.version,
            )
            for nomination, position in self.session.execute(statement).all()
        ]

    def _readiness_tracking_for_talent(
        self,
        talent_id: UUID,
        year: int,
        authorized_position_ids: frozenset[UUID] | None,
    ) -> list[CalibrationReadinessTrackingData]:
        statement = (
            select(CalibrationReadinessTracking)
            .join(
                CalibrationResult,
                CalibrationReadinessTracking.calibration_result_id
                == CalibrationResult.id,
            )
            .outerjoin(
                Nomination,
                CalibrationReadinessTracking.nomination_id == Nomination.id,
            )
            .where(
                CalibrationResult.talent_id == talent_id,
                CalibrationResult.calibration_year == year,
                or_(
                    CalibrationReadinessTracking.nomination_id.is_(None),
                    and_(
                        Nomination.talent_id == talent_id,
                        Nomination.is_deleted.is_(False),
                    ),
                ),
            )
            .order_by(
                CalibrationReadinessTracking.updated_at.desc(),
                CalibrationReadinessTracking.id.desc(),
            )
        )
        if authorized_position_ids is not None:
            statement = statement.where(
                or_(
                    and_(
                        CalibrationReadinessTracking.nomination_id.is_(None),
                        CalibrationResult.position_id.in_(
                            authorized_position_ids
                        ),
                    ),
                    Nomination.position_id.in_(authorized_position_ids),
                )
            )

        selected_rows: dict[
            tuple[str, UUID | ReadinessLevel],
            CalibrationReadinessTrackingData,
        ] = {}
        for row in self.session.scalars(statement).all():
            key: tuple[str, UUID | ReadinessLevel] = (
                ("nomination", row.nomination_id)
                if row.nomination_id is not None
                else ("readiness", row.readiness)
            )
            selected_rows.setdefault(
                key,
                CalibrationReadinessTrackingData.model_validate(
                    row,
                    from_attributes=True,
                ),
            )
        return sorted(
            selected_rows.values(),
            key=lambda row: (
                list(ReadinessLevel).index(row.readiness),
                str(row.nomination_id or ""),
            ),
        )

    @staticmethod
    def _assessment_read(assessment: TalentAssessment | None) -> AssessmentRead:
        if assessment is None:
            return AssessmentRead()
        return AssessmentRead.model_validate(assessment, from_attributes=True)

    @staticmethod
    def _draft_read(
        result: CalibrationResult | None,
        year: int,
        nominations: list[Nomination] | None = None,
        tracking_rows: list[CalibrationReadinessTrackingData] | None = None,
    ) -> CalibrationDraftRead:
        fallback = next(
            (
                item.nomination_note
                for item in nominations or []
                if item.nomination_note is not None
            ),
            None,
        )
        if tracking_rows is None:
            tracking_rows = (
                [
                    CalibrationReadinessTrackingData.model_validate(
                        row,
                        from_attributes=True,
                    )
                    for row in sorted(
                        result.readiness_tracking,
                        key=lambda item: (
                            list(ReadinessLevel).index(item.readiness),
                            str(item.nomination_id or ""),
                        ),
                    )
                ]
                if result is not None
                else []
            )
        if result is None:
            return CalibrationDraftRead(
                calibration_year=year,
                development_action=fallback,
                readiness_tracking=tracking_rows or empty_readiness_tracking(),
            )
        draft = CalibrationDraftRead.model_validate(result, from_attributes=True)
        draft = draft.model_copy(
            update={
                "readiness_tracking": tracking_rows or empty_readiness_tracking()
            }
        )
        if draft.development_action is None and fallback is not None:
            return draft.model_copy(update={"development_action": fallback})
        return draft
