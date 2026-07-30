from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.domain_errors import (
    DomainConflict,
    DomainInvalid,
    DomainNotFound,
    translate_integrity_error,
)
from app.models.enums import NominationSource
from app.models.calibration_result import CalibrationResult
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.schemas.nominations import (
    NominationCreate,
    NominationMutationRead,
    NominationPatch,
    TalentSearchItem,
)
from app.services.rule_service import RuleService
from app.services.audit_service import AuditService


NOMINATION_AUDIT_FIELDS = (
    "position_id",
    "talent_id",
    "readiness",
    "source_type",
    "manual_input",
    "nomination_note",
    "cross_gb",
    "cross_function",
    "sort_order",
    "status",
    "version",
    "is_deleted",
)

CALIBRATION_RESULT_AUDIT_FIELDS = (
    "position_id",
    "talent_id",
    "calibration_year",
    "development_action",
    "meeting_status",
    "version",
)


class NominationService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def search_talents(
        self,
        query: str,
        position_id: UUID,
        limit: int,
    ) -> list[TalentSearchItem]:
        self._get_active_position(position_id)
        normalized_query = query.strip()
        if normalized_query and len(normalized_query) < 2:
            raise DomainInvalid(
                "TALENT_SEARCH_QUERY_TOO_SHORT",
                "人才搜索至少需要两个非空字符。",
            )
        clauses = [Talent.is_active.is_(True)]
        if normalized_query:
            escaped = (
                normalized_query.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            clauses.append(Talent.display_name.ilike(f"%{escaped}%", escape="\\"))
        associated_count = func.count(func.distinct(Nomination.position_id))
        statement = (
            select(Talent, associated_count.label("associated_position_count"))
            .outerjoin(
                Nomination,
                and_(
                    Nomination.talent_id == Talent.id,
                    Nomination.is_deleted.is_(False),
                ),
            )
            .where(*clauses)
            .group_by(Talent.id)
            .order_by(func.lower(Talent.display_name), Talent.id)
            .limit(limit)
        )
        return [
            TalentSearchItem(
                id=talent.id,
                display_name=talent.display_name,
                division=talent.division,
                function_name=talent.function_name,
                location=talent.location,
                associated_position_count=count,
            )
            for talent, count in self.session.execute(statement).all()
        ]

    def create(
        self,
        position_id: UUID,
        payload: NominationCreate,
        actor: str,
        request_id: str,
    ) -> NominationMutationRead:
        position = self._get_active_position(position_id)
        talent: Talent | None = None
        if payload.talent_id is not None:
            talent = RuleService(self.session).lock_active_talent(payload.talent_id)

        nomination = Nomination(
            position_id=position_id,
            talent_id=payload.talent_id,
            readiness=payload.readiness,
            source_type=payload.source_type,
            manual_input=payload.manual_input,
            nomination_note=payload.nomination_note,
            sort_order=payload.sort_order,
            created_by=actor,
            updated_by=actor,
        )
        nomination.talent = talent
        self.session.add(nomination)
        # 同步 Talent 的 position_nomination 为 Position 的 position_name
        if talent is not None and position.position_name:
            talent.position_nomination = position.position_name
        try:
            self.session.flush()
        except IntegrityError as error:
            self.session.rollback()
            raise translate_integrity_error(error) from error
        AuditService(self.session).record(
            "NOMINATION",
            nomination.id,
            "CREATE",
            actor,
            request_id,
            {},
            AuditService.snapshot(nomination, NOMINATION_AUDIT_FIELDS),
        )
        self._commit()
        return self._to_read(nomination)

    def update(
        self,
        nomination_id: UUID,
        payload: NominationPatch,
        actor: str,
        request_id: str,
    ) -> NominationMutationRead:
        nomination = self._get_nomination(nomination_id, for_update=True)
        audit = AuditService(self.session)
        audit.ensure_version(nomination, payload.version)
        before = audit.snapshot(nomination, NOMINATION_AUDIT_FIELDS)
        changes = payload.model_dump(
            exclude_unset=True,
            exclude={"version", "calibration_year"},
        )
        if "manual_input" in changes and nomination.source_type != NominationSource.MANUAL:
            raise DomainInvalid(
                "NOMINATION_MANUAL_INPUT_FORBIDDEN",
                "下拉提名不能修改手工内容。",
            )
        if "position_id" in changes and changes["position_id"] != nomination.position_id:
            new_position = self._get_active_position(changes["position_id"])
            if nomination.talent_id is not None:
                RuleService(self.session).lock_active_talent(nomination.talent_id)
            # 同步 Talent 的 position_nomination 为新 Position 的 position_name
            if nomination.talent is not None and new_position.position_name:
                nomination.talent.position_nomination = new_position.position_name
        if "nomination_note" in changes and payload.calibration_year is not None:
            self._sync_development_action(
                nomination,
                payload.calibration_year,
                changes["nomination_note"],
                audit,
                actor,
                request_id,
            )
        for field, value in changes.items():
            setattr(nomination, field, value)
        nomination.updated_by = actor
        nomination.version += 1
        audit.record(
            "NOMINATION",
            nomination.id,
            "UPDATE",
            actor,
            request_id,
            before,
            audit.snapshot(nomination, NOMINATION_AUDIT_FIELDS),
        )
        self._commit()
        return self._to_read(nomination)

    def delete(
        self,
        nomination_id: UUID,
        expected_version: int,
        actor: str,
        request_id: str,
    ) -> None:
        nomination = self._get_nomination(nomination_id, for_update=True)
        audit = AuditService(self.session)
        audit.ensure_version(nomination, expected_version)
        before = audit.snapshot(nomination, NOMINATION_AUDIT_FIELDS)
        nomination.is_deleted = True
        nomination.deleted_at = datetime.now(timezone.utc)
        nomination.deleted_by = actor
        nomination.updated_by = actor
        nomination.version += 1
        audit.record(
            "NOMINATION",
            nomination.id,
            "DELETE",
            actor,
            request_id,
            before,
            audit.snapshot(nomination, NOMINATION_AUDIT_FIELDS),
        )
        self._commit()

    def restore(
        self,
        nomination_id: UUID,
        expected_version: int,
        actor: str,
        request_id: str,
    ) -> NominationMutationRead:
        nomination = self._get_nomination(
            nomination_id,
            include_deleted=True,
            for_update=True,
        )
        if not nomination.is_deleted:
            raise DomainConflict("NOMINATION_ALREADY_ACTIVE", "提名当前未被删除。")
        audit = AuditService(self.session)
        audit.ensure_version(nomination, expected_version)
        if nomination.talent_id is not None:
            RuleService(self.session).lock_active_talent(nomination.talent_id)
            duplicate = self.session.scalar(
                select(Nomination.id).where(
                    Nomination.id != nomination.id,
                    Nomination.position_id == nomination.position_id,
                    Nomination.talent_id == nomination.talent_id,
                    Nomination.readiness == nomination.readiness,
                    Nomination.is_deleted.is_(False),
                )
            )
        else:
            duplicate = self.session.scalar(
                select(Nomination.id).where(
                    Nomination.id != nomination.id,
                    Nomination.position_id == nomination.position_id,
                    Nomination.source_type == NominationSource.MANUAL,
                    func.lower(Nomination.manual_input)
                    == (nomination.manual_input or "").lower(),
                    Nomination.readiness == nomination.readiness,
                    Nomination.is_deleted.is_(False),
                )
            )
        if duplicate is not None:
            raise DomainConflict(
                "NOMINATION_RESTORE_CONFLICT",
                "存在冲突的有效提名，无法恢复。",
            )
        before = audit.snapshot(nomination, NOMINATION_AUDIT_FIELDS)
        nomination.is_deleted = False
        nomination.deleted_at = None
        nomination.deleted_by = None
        nomination.updated_by = actor
        nomination.version += 1
        audit.record(
            "NOMINATION",
            nomination.id,
            "RESTORE",
            actor,
            request_id,
            before,
            audit.snapshot(nomination, NOMINATION_AUDIT_FIELDS),
        )
        self._commit()
        return self._to_read(nomination)

    def _sync_development_action(
        self,
        nomination: Nomination,
        calibration_year: int,
        development_action: str | None,
        audit: AuditService,
        actor: str,
        request_id: str,
    ) -> None:
        if nomination.talent_id is None:
            return

        result = self.session.scalar(
            select(CalibrationResult)
            .where(
                CalibrationResult.position_id == nomination.position_id,
                CalibrationResult.talent_id == nomination.talent_id,
                CalibrationResult.calibration_year == calibration_year,
            )
            .with_for_update()
        )
        if result is None:
            result = CalibrationResult(
                position_id=nomination.position_id,
                talent_id=nomination.talent_id,
                calibration_year=calibration_year,
                version=1,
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
            before = audit.snapshot(result, CALIBRATION_RESULT_AUDIT_FIELDS)
            result.version += 1
            action = "UPDATE"

        result.development_action = development_action
        result.updated_by = actor
        self.session.flush()
        audit.record(
            "CALIBRATION_RESULT",
            result.id,
            action,
            actor,
            request_id,
            before,
            audit.snapshot(result, CALIBRATION_RESULT_AUDIT_FIELDS),
        )

    def _get_active_position(self, position_id: UUID) -> Position:
        position = self.session.get(Position, position_id)
        if position is None or not position.is_active:
            raise DomainNotFound("POSITION_NOT_FOUND", "岗位不存在。")
        return position

    def _get_nomination(
        self,
        nomination_id: UUID,
        *,
        include_deleted: bool = False,
        for_update: bool = False,
    ) -> Nomination:
        statement = (
            select(Nomination)
            .where(Nomination.id == nomination_id)
            .options(joinedload(Nomination.talent))
        )
        if not include_deleted:
            statement = statement.where(Nomination.is_deleted.is_(False))
        if for_update:
            statement = statement.with_for_update(of=Nomination)
        nomination = self.session.scalar(statement)
        if nomination is None:
            raise DomainNotFound("NOMINATION_NOT_FOUND", "提名不存在。")
        return nomination

    def _commit(self) -> None:
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise translate_integrity_error(error) from error

    def _to_read(self, nomination: Nomination) -> NominationMutationRead:
        return NominationMutationRead(
            id=nomination.id,
            position_id=nomination.position_id,
            talent_id=nomination.talent_id,
            display_name=(
                nomination.talent.display_name if nomination.talent is not None else None
            ),
            readiness=nomination.readiness,
            source_type=nomination.source_type,
            manual_input=nomination.manual_input,
            nomination_note=nomination.nomination_note,
            cross_gb=nomination.cross_gb,
            cross_function=nomination.cross_function,
            sort_order=nomination.sort_order,
            version=nomination.version,
            reminders=RuleService(self.session).active_reminders(nomination.position_id),
        )
