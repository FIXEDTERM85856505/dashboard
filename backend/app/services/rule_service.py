import re
from uuid import UUID

from sqlalchemy import String, and_, case, cast, exists, func, select
from sqlalchemy.orm import Session, joinedload

from app.core.domain_errors import DomainNotFound
from app.models.enums import NominationSource, ReadinessLevel
from app.models.nomination import Nomination
from app.models.position import Position
from app.models.talent import Talent
from app.models.talent_assessment import TalentAssessment
from app.schemas.dashboard import DashboardSummary
from app.schemas.rules import RuleResult


class RuleService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_dashboard_summary(self, clauses: list[object]) -> DashboardSummary:
        successor_count = (
            select(func.count(Nomination.id))
            .where(
                Nomination.position_id == Position.id,
                Nomination.is_deleted.is_(False),
            )
            .correlate(Position)
            .scalar_subquery()
        )
        ready_now = exists().where(
            Nomination.position_id == Position.id,
            Nomination.readiness == ReadinessLevel.READY_NOW,
            Nomination.is_deleted.is_(False),
        ).correlate(Position)
        cross_coverage = (
            select(Nomination.id)
            .join(Talent, Nomination.talent_id == Talent.id)
            .where(
                Nomination.position_id == Position.id,
                Nomination.is_deleted.is_(False),
                Talent.is_active.is_(True),
                Talent.division.is_not(None),
                func.lower(Talent.division) != func.lower(Position.division),
            )
            .exists()
            .correlate(Position)
        )
        successor_identity = case(
            (
                and_(
                    Nomination.talent_id.is_not(None),
                    Talent.is_active.is_(True),
                ),
                cast(Nomination.talent_id, String),
            ),
            (
                and_(
                    Nomination.source_type == NominationSource.MANUAL,
                    func.length(func.btrim(Nomination.manual_input)) > 0,
                ),
                func.concat(
                    "manual:",
                    func.lower(func.btrim(Nomination.manual_input)),
                ),
            ),
        )
        row = self.session.execute(
            select(
                func.count(func.distinct(successor_identity))
                .filter(Nomination.is_deleted.is_(False))
                .label("total_successors"),
                func.count(func.distinct(Position.id)).label("total_positions"),
                func.count(func.distinct(Position.id))
                .filter(successor_count >= 2)
                .label("positions_with_two_successors"),
                func.count(func.distinct(Position.id))
                .filter(ready_now)
                .label("positions_with_ready_now_successor"),
                func.count(func.distinct(Position.id))
                .filter(cross_coverage)
                .label("positions_with_cross_gb_successor"),
            )
            .select_from(Position)
            .outerjoin(Nomination, Nomination.position_id == Position.id)
            .outerjoin(Talent, Talent.id == Nomination.talent_id)
            .where(*clauses)
        ).one()
        total_positions = int(row.total_positions or 0)

        def percentage(value: int) -> float:
            return round(value * 100 / total_positions, 1) if total_positions else 0.0

        return DashboardSummary(
            **row._mapping,
            positions_with_two_successors_percentage=percentage(
                int(row.positions_with_two_successors or 0)
            ),
            positions_with_ready_now_successor_percentage=percentage(
                int(row.positions_with_ready_now_successor or 0)
            ),
            positions_with_cross_gb_successor_percentage=percentage(
                int(row.positions_with_cross_gb_successor or 0)
            ),
        )

    def position_rules(self, position_id: UUID) -> list[RuleResult]:
        statement = (
            select(Position)
            .where(Position.id == position_id, Position.is_active.is_(True))
            .options(
                joinedload(Position.nominations)
                .joinedload(Nomination.talent)
                .joinedload(Talent.assessment)
            )
        )
        position = self.session.execute(statement).unique().scalar_one_or_none()
        if position is None:
            raise DomainNotFound("POSITION_NOT_FOUND", "岗位不存在。")
        return self.position_rules_for_loaded(position)

    def position_rules_for_loaded(self, position: Position) -> list[RuleResult]:
        nominations = [item for item in position.nominations if not item.is_deleted]
        valid = [
            item
            for item in nominations
            if item.source_type == NominationSource.MANUAL
            or (item.talent is not None and item.talent.is_active)
        ]
        unique_successors = {
            str(item.talent_id) if item.talent_id else f"manual:{item.id}" for item in valid
        }
        rules = [
            self._result(
                "RULE-01", "Successor coverage", len(unique_successors) >= 2,
                "岗位至少需要 2 名有效继任者。", {"current": len(unique_successors), "required": 2},
            ),
            self._result(
                "RULE-02", "Ready-now coverage",
                any(item.readiness == ReadinessLevel.READY_NOW for item in valid),
                "岗位至少需要 1 名 Ready-now 人才。", {"required": 1},
            ),
            self._result(
                "RULE-03", "Cross-organization coverage",
                any(
                    item.cross_gb
                    or (item.talent and item.talent.assessment and item.talent.assessment.cross_division)
                    for item in valid
                ),
                "岗位至少需要 1 名 Cross-GB 或 Cross-Division 人才。", {"required": 1},
            ),
            self._result(
                "RULE-06", "Risk trigger",
                not position.vacancy_risk or bool((position.vacancy_triggers or "").strip()),
                "风险岗位必须填写风险原因或 Trigger。", {"risk_position": position.vacancy_risk},
            ),
            self._result(
                "RULE-07", "Manual nomination reason",
                all(
                    item.source_type != NominationSource.MANUAL
                    or bool((item.nomination_note or "").strip())
                    for item in nominations
                ),
                "手工候选人必须填写原因或备注。",
                {"manual_count": sum(item.source_type == NominationSource.MANUAL for item in nominations)},
            ),
        ]
        return rules

    def active_reminders(self, position_id: UUID) -> list[RuleResult]:
        return [rule for rule in self.position_rules(position_id) if rule.status != "MEET"]

    def active_reminders_for_loaded(self, position: Position) -> list[RuleResult]:
        return [
            rule
            for rule in self.position_rules_for_loaded(position)
            if rule.status != "MEET"
        ]

    def lock_active_talent(self, talent_id: UUID) -> Talent:
        talent = self.session.scalar(
            select(Talent).where(Talent.id == talent_id).with_for_update()
        )
        if talent is None or not talent.is_active:
            raise DomainNotFound("TALENT_NOT_FOUND", "人才不存在。")
        return talent

    def talent_checks(
        self,
        talent: Talent,
        nominations: list[Nomination],
        assessment: TalentAssessment | None,
    ) -> list[RuleResult]:
        performance_fallback = (
            None if talent.successor_no is not None else talent.performance
        )
        return [
            self._imported_check(
                "PERFORMANCE", "Performance Check", talent.performance_check,
                self._value_check(
                    "PERFORMANCE", "Performance Check", performance_fallback
                ),
            ),
            self._imported_check(
                "TENURE", "Tenure Check", talent.tenure_check,
                self._duration_check("TENURE", "Tenure Check", talent.tenure_count, warning_at=2),
            ),
            self._imported_check(
                "RETIREMENT", "Retirement Check", talent.retirement_check,
                self._duration_check("RETIREMENT", "Retirement Check", talent.retirement_countdown, warning_at=3, inverse=True),
            ),
            self._tp_check(talent),
            self._imported_check(
                "CAREER_ELEMENT", "TP2/TP3 Career Element",
                talent.career_element_check, self._career_check(assessment),
            ),
            self._result(
                "READINESS_POOL", "Readiness Pool", bool(nominations),
                "人才需要存在当前岗位的有效成熟度提名。", {"nomination_count": len(nominations)},
            ),
        ]

    @classmethod
    def _imported_check(
        cls,
        code: str,
        label: str,
        imported: bool | None,
        fallback: RuleResult,
    ) -> RuleResult:
        if imported is None:
            return fallback
        return cls._result(code, label, imported, "当前结果未满足要求。", {})

    @staticmethod
    def _result(code: str, label: str, meet: bool, message: str, params: dict[str, object]) -> RuleResult:
        return RuleResult(
            code=code, label=label, status="MEET" if meet else "NOT_MEET",
            severity="info" if meet else "error", message="已满足。" if meet else message, params=params,
        )

    @staticmethod
    def _value_check(code: str, label: str, value: str | None) -> RuleResult:
        if not value:
            return RuleResult(code=code, label=label, status="NOT_AVAILABLE", severity="warning", message="缺少检查数据。")
        normalized = value.strip().lower()
        if normalized in {"low", "needs improvement", "not meet"}:
            return RuleResult(code=code, label=label, status="NOT_MEET", severity="error", message="当前结果未满足要求。")
        if normalized in {"high", "strong", "meet", "meets"}:
            return RuleResult(code=code, label=label, status="MEET", severity="info", message="已满足。")
        return RuleResult(code=code, label=label, status="WARNING", severity="warning", message="需要人工确认。")

    @staticmethod
    def _duration_check(code: str, label: str, value: str | None, warning_at: int, inverse: bool = False) -> RuleResult:
        if not value:
            return RuleResult(code=code, label=label, status="NOT_AVAILABLE", severity="warning", message="缺少检查数据。")
        match = re.search(r"\d+", value)
        if not match:
            return RuleResult(code=code, label=label, status="WARNING", severity="warning", message="数据格式需要人工确认。")
        years = int(match.group())
        warning = years <= warning_at if inverse else years < warning_at
        return RuleResult(code=code, label=label, status="WARNING" if warning else "MEET", severity="warning" if warning else "info", message="接近规则阈值。" if warning else "已满足。", params={"years": years})

    @staticmethod
    def _tp_check(talent: Talent) -> RuleResult:
        if not talent.tp_info and talent.tp_year is None:
            return RuleResult(code="TP_INFO", label="TP Info", status="NOT_AVAILABLE", severity="warning", message="缺少 TP 信息。")
        complete = bool(talent.tp_info) and talent.tp_year is not None
        return RuleResult(code="TP_INFO", label="TP Info", status="MEET" if complete else "WARNING", severity="info" if complete else "warning", message="已满足。" if complete else "TP 信息不完整。")

    @staticmethod
    def _career_check(assessment: TalentAssessment | None) -> RuleResult:
        fields = [] if assessment is None else [assessment.cross_division, assessment.cross_function, assessment.international_experience, assessment.leadership_experience, assessment.project_experience]
        if not fields or all(value is None for value in fields):
            return RuleResult(code="CAREER_ELEMENT", label="TP2/TP3 Career Element", status="NOT_AVAILABLE", severity="warning", message="缺少 Career Element 数据。")
        meet = any(value is True for value in fields)
        return RuleResult(code="CAREER_ELEMENT", label="TP2/TP3 Career Element", status="MEET" if meet else "NOT_MEET", severity="info" if meet else "error", message="已满足。" if meet else "没有满足的 Career Element。")
