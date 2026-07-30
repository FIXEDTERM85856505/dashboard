from dataclasses import dataclass
from math import ceil
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.domain_errors import DomainNotFound
from app.models.enums import ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.schemas.dashboard import (
    DashboardSummary,
    NominationSummary,
    PositionFlagUpdate,
    PositionListItem,
    PositionPage,
    ReadinessGroups,
)
from app.services.audit_service import AuditService
from app.services.rule_service import RuleService

POSITION_FLAG_AUDIT_FIELDS = ("vacancy_risk", "version")


@dataclass(frozen=True)
class DashboardFilters:
    q: str | None = None
    position_level: str | None = None
    division: tuple[str, ...] = ()
    function_name: tuple[str, ...] = ()
    location: tuple[str, ...] = ()
    vacancy_risk: bool | None = None
    readiness: ReadinessLevel | None = None
    cross_gb: bool | None = None
    cross_function: bool | None = None


class DashboardService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_summary(self, filters: DashboardFilters) -> DashboardSummary:
        clauses = self._filter_clauses(filters)
        return RuleService(self.session).get_dashboard_summary(clauses)

    def get_authorized_summary(
        self,
        filters: DashboardFilters,
        position_ids: frozenset[UUID] | None,
    ) -> DashboardSummary:
        clauses = self._filter_clauses(filters, position_ids)
        return RuleService(self.session).get_dashboard_summary(clauses)

    def list_positions(
        self,
        filters: DashboardFilters,
        page: int,
        page_size: int,
        position_ids: frozenset[UUID] | None = None,
    ) -> PositionPage:
        clauses = self._filter_clauses(filters, position_ids)
        total = self.session.scalar(
            select(func.count(Position.id)).where(*clauses)
        ) or 0

        statement = (
            select(Position)
            .where(*clauses)
            .options(
                joinedload(Position.incumbent),
                joinedload(Position.nominations)
                .joinedload(Nomination.talent)
                .joinedload(Talent.assessment),
            )
            .order_by(Position.position_code, Position.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        positions = self.session.execute(statement).unique().scalars().all()
        return PositionPage(
            items=[self._to_list_item(position) for position in positions],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=ceil(total / page_size) if total else 0,
        )

    def get_position(self, position_id: UUID) -> PositionListItem:
        statement = (
            select(Position)
            .where(Position.id == position_id, Position.is_active.is_(True))
            .options(
                joinedload(Position.incumbent),
                joinedload(Position.nominations)
                .joinedload(Nomination.talent)
                .joinedload(Talent.assessment),
            )
        )
        position = self.session.execute(statement).unique().scalar_one_or_none()
        if position is None:
            raise DomainNotFound("POSITION_NOT_FOUND", "岗位不存在。")
        return self._to_list_item(position)

    def update_flag(
        self,
        position_id: UUID,
        payload: PositionFlagUpdate,
        actor: str,
        request_id: str,
    ) -> PositionListItem:
        position = self.session.scalar(
            select(Position)
            .where(Position.id == position_id, Position.is_active.is_(True))
            .with_for_update()
        )
        if position is None:
            raise DomainNotFound("POSITION_NOT_FOUND", "岗位不存在。")

        audit_service = AuditService(self.session)
        audit_service.ensure_version(position, payload.version)
        before = audit_service.snapshot(position, POSITION_FLAG_AUDIT_FIELDS)
        position.vacancy_risk = payload.vacancy_risk
        position.version += 1
        audit_service.record(
            "POSITION",
            position.id,
            "UPDATE",
            actor,
            request_id,
            before,
            audit_service.snapshot(position, POSITION_FLAG_AUDIT_FIELDS),
        )
        self.session.commit()
        return self.get_position(position.id)

    def list_positions_for_export(self, filters: DashboardFilters) -> list[Position]:
        """复用 Dashboard 筛选语义，导出不额外维护一套过滤规则。"""
        statement = (
            select(Position)
            .where(*self._filter_clauses(filters))
            .options(
                joinedload(Position.incumbent),
                joinedload(Position.nominations).joinedload(Nomination.talent),
            )
            .order_by(Position.position_code, Position.id)
        )
        return list(self.session.execute(statement).unique().scalars().all())

    def _filter_clauses(
        self,
        filters: DashboardFilters,
        position_ids: frozenset[UUID] | None = None,
    ) -> list[ColumnElement[bool]]:
        clauses: list[ColumnElement[bool]] = [Position.is_active.is_(True)]

        if position_ids is not None:
            clauses.append(Position.id.in_(position_ids))

        if query := self._clean(filters.q):
            pattern = self._contains_pattern(query)
            clauses.append(
                or_(
                    Position.position_code.ilike(pattern, escape="\\"),
                    Position.position_name.ilike(pattern, escape="\\"),
                    Position.incumbent.has(
                        Talent.display_name.ilike(pattern, escape="\\")
                    ),
                    Position.nominations.any(
                        and_(
                            Nomination.is_deleted.is_(False),
                            Nomination.talent.has(
                                Talent.display_name.ilike(pattern, escape="\\")
                            ),
                        )
                    ),
                )
            )
        if position_level := self._clean(filters.position_level):
            clauses.append(
                func.lower(Position.position_level) == position_level.lower()
            )
        if divisions := self._clean_values(filters.division):
            clauses.append(func.lower(Position.division).in_(divisions))
        if function_names := self._clean_values(filters.function_name):
            clauses.append(func.lower(Position.function_name).in_(function_names))
        if locations := self._clean_values(filters.location):
            clauses.append(func.lower(Position.location).in_(locations))
        if filters.vacancy_risk is not None:
            clauses.append(Position.vacancy_risk.is_(filters.vacancy_risk))
        if filters.readiness is not None:
            clauses.append(
                Position.nominations.any(
                    and_(
                        Nomination.is_deleted.is_(False),
                        Nomination.readiness == filters.readiness,
                    )
                )
            )
        if filters.cross_gb is not None:
            clauses.append(
                self._nomination_flag_clause(
                    Nomination.cross_gb,
                    filters.cross_gb,
                )
            )
        if filters.cross_function is not None:
            clauses.append(
                self._nomination_flag_clause(
                    Nomination.cross_function,
                    filters.cross_function,
                )
            )

        return clauses

    
    def _nomination_flag_clause(
        field: ColumnElement[bool | None],
        value: bool,
    ) -> ColumnElement[bool]:
        has_enabled_nomination = (
            select(Nomination.id)
            .where(
                Nomination.position_id == Position.id,
                Nomination.is_deleted.is_(False),
                field.is_(True),
            )
            .exists()
        )
        return has_enabled_nomination if value else ~has_enabled_nomination

    @staticmethod
    def _clean_values(values: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(
            value.strip().lower()
            for value in values
            if value.strip()
        ))

    @staticmethod
    def _clean(value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @staticmethod
    def _contains_pattern(value: str) -> str:
        escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return f"%{escaped}%"

    def _to_list_item(self, position: Position) -> PositionListItem:
        groups = ReadinessGroups()
        ordered_nominations = sorted(
            (item for item in position.nominations if not item.is_deleted),
            key=lambda nomination: (
                nomination.sort_order,
                nomination.talent.display_name
                if nomination.talent is not None
                else nomination.manual_input or "",
            ),
        )
        for nomination in ordered_nominations:
            summary = NominationSummary(
                id=nomination.id,
                talent_id=nomination.talent_id,
                display_name=(
                    nomination.talent.display_name
                    if nomination.talent is not None
                    else None
                ),
                source_type=nomination.source_type,
                manual_input=nomination.manual_input,
                cross_gb=nomination.cross_gb,
                readiness=nomination.readiness,
                nomination_note=nomination.nomination_note,
                sort_order=nomination.sort_order,
                version=nomination.version,
            )
            if nomination.readiness == ReadinessLevel.READY_NOW:
                groups.ready_now.append(summary)
            elif nomination.readiness == ReadinessLevel.READY_2_3_YEARS:
                groups.ready_2_3_years.append(summary)
            else:
                groups.ready_3_plus_years.append(summary)

        return PositionListItem(
            id=position.id,
            position_code=position.position_code,
            position_name=position.position_name,
            position_level=position.position_level,
            division=position.division,
            function_name=position.function_name,
            location=position.location,
            incumbent_talent_id=position.incumbent_talent_id,
            incumbent_name=(
                position.incumbent_name_snapshot
                or (
                    position.incumbent.display_name
                    if position.incumbent is not None
                    else None
                )
            ),
            vacancy_risk=position.vacancy_risk,
            version=position.version,
            nominations=groups,
            reminders=RuleService(self.session).active_reminders_for_loaded(position),
        )
