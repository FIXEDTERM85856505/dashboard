from math import ceil
from typing import Callable
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.domain_errors import (
    DomainConflict,
    DomainNotFound,
    translate_integrity_error,
)
from app.models.calibration_result import CalibrationResult
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.talents import (
    TalentAdminCreate,
    TalentAdminPage,
    TalentAdminPatch,
    TalentAdminRead,
    TalentAdminNominationRead,
)
from app.services.audit_service import AuditService


TALENT_ADMIN_AUDIT_FIELDS = (
    "employee_ref",
    "display_name",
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
    "is_active",
    "version",
)


class TalentService:
    def __init__(self, unit_of_work_factory: Callable[[], UnitOfWork] = UnitOfWork) -> None:
        self.unit_of_work_factory = unit_of_work_factory

    def delete(self, talent_id: UUID) -> None:
        with self.unit_of_work_factory() as unit_of_work:
            if unit_of_work.session is None:
                raise RuntimeError("UnitOfWork 未初始化。")

            talent = unit_of_work.talents.get(talent_id)
            if talent is None:
                raise DomainNotFound("TALENT_NOT_FOUND", "人才不存在。")

            association_queries = (
                select(Position.id).where(Position.incumbent_talent_id == talent_id).limit(1),
                select(Nomination.id).where(Nomination.talent_id == talent_id).limit(1),
                select(CalibrationResult.id)
                .where(CalibrationResult.talent_id == talent_id)
                .limit(1),
            )
            if any(
                unit_of_work.session.scalar(statement) is not None
                for statement in association_queries
            ):
                raise DomainConflict(
                    "TALENT_IN_USE",
                    "人才仍关联岗位、提名或校准结果，不能删除。",
                )

            unit_of_work.session.delete(talent)


class TalentAdminService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(
        self,
        *,
        query: str | None,
        is_active: bool | None,
        page: int,
        page_size: int,
    ) -> TalentAdminPage:
        clauses = []
        if normalized_query := (query or "").strip():
            escaped = (
                normalized_query.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            pattern = f"%{escaped}%"
            clauses.append(
                or_(
                    Talent.employee_ref.ilike(pattern, escape="\\"),
                    Talent.display_name.ilike(pattern, escape="\\"),
                    Talent.division.ilike(pattern, escape="\\"),
                    Talent.function_name.ilike(pattern, escape="\\"),
                    Talent.location.ilike(pattern, escape="\\"),
                )
            )
        if is_active is not None:
            clauses.append(Talent.is_active.is_(is_active))

        total = self.session.scalar(
            select(func.count()).select_from(Talent).where(*clauses)
        ) or 0
        talents = self.session.scalars(
            select(Talent)
            .where(*clauses)
            .options(
                selectinload(Talent.incumbent_positions),
                selectinload(Talent.nominations).joinedload(Nomination.position),
            )
            .order_by(func.lower(Talent.display_name), Talent.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return TalentAdminPage(
            items=[self._to_read(talent) for talent in talents],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=ceil(total / page_size) if total else 0,
        )

    def create(
        self,
        payload: TalentAdminCreate,
        actor: str,
        request_id: str,
    ) -> TalentAdminRead:
        talent = Talent(**payload.model_dump(), version=1)
        audit = AuditService(self.session)
        try:
            self.session.add(talent)
            self._flush()
            audit.record(
                "TALENT",
                talent.id,
                "CREATE",
                actor,
                request_id,
                {},
                audit.snapshot(talent, TALENT_ADMIN_AUDIT_FIELDS),
            )
            self._commit()
        except Exception:
            self.session.rollback()
            raise
        return self._to_read(talent)

    def update(
        self,
        talent_id: UUID,
        payload: TalentAdminPatch,
        actor: str,
        request_id: str,
    ) -> TalentAdminRead:
        try:
            talent = self._get_for_update(talent_id)
            audit = AuditService(self.session)
            audit.ensure_version(talent, payload.version)
            changes = payload.model_dump(exclude={"version"}, exclude_unset=True)
            if not changes:
                self.session.commit()
                return self._to_read(talent)
            if changes.get("is_active") is False and talent.is_active:
                self._ensure_not_in_use(talent.id)
            before = audit.snapshot(talent, TALENT_ADMIN_AUDIT_FIELDS)
            for field_name, value in changes.items():
                setattr(talent, field_name, value)
            talent.version += 1
            self._flush()
            audit.record(
                "TALENT",
                talent.id,
                "UPDATE",
                actor,
                request_id,
                before,
                audit.snapshot(talent, TALENT_ADMIN_AUDIT_FIELDS),
            )
            self._commit()
            return self._to_read(talent)
        except Exception:
            self.session.rollback()
            raise

    def delete(
        self,
        talent_id: UUID,
        expected_version: int,
        actor: str,
        request_id: str,
    ) -> None:
        try:
            talent = self._get_for_update(talent_id)
            audit = AuditService(self.session)
            audit.ensure_version(talent, expected_version)
            self._ensure_not_in_use(talent.id)
            before = audit.snapshot(talent, TALENT_ADMIN_AUDIT_FIELDS)
            self.session.delete(talent)
            self._flush()
            audit.record(
                "TALENT",
                talent.id,
                "DELETE",
                actor,
                request_id,
                before,
                {},
            )
            self._commit()
        except Exception:
            self.session.rollback()
            raise

    def _get_for_update(self, talent_id: UUID) -> Talent:
        talent = self.session.scalar(
            select(Talent).where(Talent.id == talent_id).with_for_update()
        )
        if talent is None:
            raise DomainNotFound("TALENT_NOT_FOUND", "人才不存在。")
        return talent

    def _ensure_not_in_use(self, talent_id: UUID) -> None:
        association_queries = (
            select(Position.id)
            .where(Position.incumbent_talent_id == talent_id)
            .limit(1),
            select(Nomination.id).where(Nomination.talent_id == talent_id).limit(1),
            select(CalibrationResult.id)
            .where(CalibrationResult.talent_id == talent_id)
            .limit(1),
        )
        if any(
            self.session.scalar(statement) is not None
            for statement in association_queries
        ):
            raise DomainConflict(
                "TALENT_IN_USE",
                "人才仍关联岗位、提名或校准结果，不能删除或停用。",
            )

    def _commit(self) -> None:
        try:
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise translate_integrity_error(error) from error

    def _flush(self) -> None:
        try:
            self.session.flush()
        except IntegrityError as error:
            self.session.rollback()
            raise translate_integrity_error(error) from error

    @staticmethod
    def _to_read(talent: Talent) -> TalentAdminRead:
        nominations = [
            TalentAdminNominationRead(
                position_id=nomination.position_id,
                position_code=nomination.position.position_code,
                position_name=nomination.position.position_name,
                readiness=nomination.readiness,
                nomination_note=nomination.nomination_note,
            )
            for nomination in sorted(
                (item for item in talent.nominations if not item.is_deleted),
                key=lambda item: (
                    item.position.position_code,
                    item.readiness.value,
                    item.sort_order,
                ),
            )
        ]
        payload = {
            field_name: getattr(talent, field_name)
            for field_name in TalentAdminRead.model_fields
            if field_name not in {"nominations", "talent_card_available"}
        }
        return TalentAdminRead.model_validate(
            {
                **payload,
                "talent_card_available": any(
                    position.is_active for position in talent.incumbent_positions
                )
                or any(
                    not item.is_deleted and item.position.is_active
                    for item in talent.nominations
                ),
                "nominations": nominations,
            }
        )
