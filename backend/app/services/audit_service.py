from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from math import ceil
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.domain_errors import DomainVersionConflict
from app.models.audit_log import AuditLog
from app.schemas.audit import AuditLogPage, AuditLogRead


SENSITIVE_FIELDS = {
    "manual_input",
    "nomination_note",
    "competency_leadership",
    "potential_willingness",
    "mobility_check",
    "movement_notes",
    "ready_now_result",
    "ready_2_3_result",
    "ready_3_5_result",
    "development_action",
    "next_step_development",
    "follow_up_action",
    "responsible",
    "tracking_time",
    "vacancy_triggers",
    "incumbent_name_snapshot",
    "employee_ref",
    "display_name",
    "division",
    "function_name",
    "location",
    "current_position_since",
    "grade",
    "performance",
    "tp_info",
    "tp_year",
    "retirement_countdown",
    "tenure_count",
    "position_nomination",
    "readiness_recommendation",
    "is_unstable",
    "key_to_retain",
    "span_of_control",
}


class AuditService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        entity_type: str,
        entity_id: UUID,
        action: str,
        actor: str,
        request_id: str,
        before: dict[str, object],
        after: dict[str, object],
    ) -> None:
        changes: dict[str, object] = {}
        for field in sorted(set(before).union(after)):
            previous = self._json_value(before.get(field))
            current = self._json_value(after.get(field))
            if previous == current:
                continue
            if field in SENSITIVE_FIELDS:
                changes[field] = {"changed": True}
            else:
                changes[field] = {"before": previous, "after": current}
        self.session.add(
            AuditLog(
                entity_type=entity_type,
                entity_id=entity_id,
                action=action,
                actor=actor,
                request_id=request_id,
                changes=changes,
            )
        )

    def list_logs(
        self,
        *,
        start_at: datetime | None,
        end_at: datetime | None,
        actor: str | None,
        entity_type: str | None,
        action: str | None,
        page: int,
        page_size: int,
    ) -> AuditLogPage:
        clauses = []
        if start_at is not None:
            clauses.append(AuditLog.created_at >= start_at)
        if end_at is not None:
            clauses.append(AuditLog.created_at <= end_at)
        if actor:
            clauses.append(AuditLog.actor == actor.strip())
        if entity_type:
            clauses.append(AuditLog.entity_type == entity_type.strip().upper())
        if action:
            clauses.append(AuditLog.action == action.strip().upper())
        total = self.session.scalar(
            select(func.count()).select_from(AuditLog).where(*clauses)
        ) or 0
        statement = (
            select(AuditLog)
            .where(*clauses)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self.session.scalars(statement).all())
        return AuditLogPage(
            items=[AuditLogRead.model_validate(item, from_attributes=True) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=ceil(total / page_size) if total else 0,
        )

    @staticmethod
    def snapshot(entity: object, fields: tuple[str, ...]) -> dict[str, object]:
        return {field: getattr(entity, field) for field in fields}

    @staticmethod
    def ensure_version(entity: object, expected_version: int) -> None:
        current_version = int(getattr(entity, "version"))
        if current_version == expected_version:
            return
        latest: dict[str, object] = {
            "id": str(getattr(entity, "id", getattr(entity, "talent_id", ""))),
            "version": current_version,
        }
        for field in ("updated_at", "meeting_status", "is_deleted"):
            if hasattr(entity, field):
                latest[field] = AuditService._json_value(getattr(entity, field))
        raise DomainVersionConflict(latest)

    @staticmethod
    def _json_value(value: object) -> object:
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, UUID):
            return str(value)
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        return value
