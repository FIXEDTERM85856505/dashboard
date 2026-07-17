from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.domain_errors import (
    DomainConflict,
    DomainForbidden,
    DomainNotFound,
    translate_integrity_error,
)
from app.models.calibration_result import CalibrationResult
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
    CalibrationPosition,
    CalibrationTalent,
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


class CalibrationService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_detail(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
    ) -> CalibrationDetailRead:
        position, talent, nominations = self._get_context(position_id, talent_id)
        assessment = self.session.get(TalentAssessment, talent_id)
        result = self._get_result(position_id, talent_id, year)
        return CalibrationDetailRead(
            position=CalibrationPosition.model_validate(position, from_attributes=True),
            talent=CalibrationTalent.model_validate(talent, from_attributes=True),
            nominations=[
                CalibrationNomination.model_validate(item, from_attributes=True)
                for item in nominations
            ],
            assessment=self._assessment_read(assessment),
            checks=RuleService(self.session).talent_checks(talent, nominations, assessment),
            meeting_result=self._draft_read(result, year),
        )

    def get_incumbent_card(
        self,
        position_id: UUID,
        talent_id: UUID,
        year: int,
    ) -> CalibrationDetailRead:
        context = self.session.execute(
            select(Position, Talent)
            .join(Talent, Talent.id == Position.incumbent_talent_id)
            .where(
                Position.id == position_id,
                Position.is_active.is_(True),
                Talent.id == talent_id,
                Talent.is_active.is_(True),
            )
        ).one_or_none()
        if context is None:
            raise DomainNotFound(
                "TALENT_CARD_CONTEXT_NOT_FOUND",
                "人才卡片上下文不存在。",
            )
        position, talent = context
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
        assessment = self.session.get(TalentAssessment, talent_id)
        result = self._get_result(position_id, talent_id, year)
        return CalibrationDetailRead(
            position=CalibrationPosition.model_validate(position, from_attributes=True),
            talent=CalibrationTalent.model_validate(talent, from_attributes=True),
            nominations=[
                CalibrationNomination.model_validate(item, from_attributes=True)
                for item in nominations
            ],
            assessment=self._assessment_read(assessment),
            checks=RuleService(self.session).talent_checks(talent, nominations, assessment),
            meeting_result=self._draft_read(result, year),
        )

    def save_assessment(
        self,
        talent_id: UUID,
        payload: AssessmentData,
        actor: str,
        request_id: str,
        authorized_position_ids: frozenset[UUID] | None = None,
    ) -> AssessmentRead:
        talent = self.session.scalar(
            select(Talent).where(Talent.id == talent_id).with_for_update()
        )
        if talent is None or not talent.is_active:
            if authorized_position_ids is not None:
                # 岗位编辑者不应通过响应差异探测全局人才是否存在。
                raise DomainForbidden(
                    "POSITION_ACCESS_DENIED",
                    "当前用户没有该人才所属岗位权限。",
                )
            raise DomainNotFound("TALENT_NOT_FOUND", "人才不存在。")
        if authorized_position_ids is not None:
            affected_position_ids = frozenset(
                self.session.scalars(
                    select(Nomination.position_id)
                    .join(Position, Position.id == Nomination.position_id)
                    .where(
                        Nomination.talent_id == talent_id,
                        Nomination.is_deleted.is_(False),
                        Position.is_active.is_(True),
                    )
                    .distinct()
                ).all()
            )
            # 在人才行锁内做最终授权检查，与新增/恢复提名形成同一串行化边界。
            if not affected_position_ids or not affected_position_ids.issubset(
                authorized_position_ids
            ):
                raise DomainForbidden(
                    "POSITION_ACCESS_DENIED",
                    "当前用户没有该人才所属岗位权限。",
                )
        assessment = self.session.scalar(
            select(TalentAssessment)
            .where(TalentAssessment.talent_id == talent_id)
            .with_for_update()
        )
        audit = AuditService(self.session)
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
    ) -> CalibrationDraftRead:
        self._get_context(position_id, talent_id, for_update=True)
        result = self._get_result(position_id, talent_id, year, for_update=True)
        audit = AuditService(self.session)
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
        for field, value in payload.model_dump(exclude={"version"}).items():
            setattr(result, field, value)
        result.updated_by = actor
        self.session.flush()
        audit.record(
            "CALIBRATION_RESULT",
            result.id,
            action,
            actor,
            request_id,
            before,
            audit.snapshot(result, CALIBRATION_AUDIT_FIELDS),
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

    @staticmethod
    def _assessment_read(assessment: TalentAssessment | None) -> AssessmentRead:
        if assessment is None:
            return AssessmentRead()
        return AssessmentRead.model_validate(assessment, from_attributes=True)

    @staticmethod
    def _draft_read(
        result: CalibrationResult | None,
        year: int,
    ) -> CalibrationDraftRead:
        if result is None:
            return CalibrationDraftRead(calibration_year=year)
        return CalibrationDraftRead.model_validate(result, from_attributes=True)
