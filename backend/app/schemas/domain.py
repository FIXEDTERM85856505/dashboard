from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums import NominationSource, ReadinessLevel


class DomainSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TalentRead(DomainSchema):
    id: UUID
    display_name: str
    grade: str | None
    division: str | None
    function_name: str | None
    location: str | None
    current_position_since: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class PositionRead(DomainSchema):
    id: UUID
    position_code: str
    position_name: str | None
    position_level: str | None
    division: str
    function_name: str | None
    location: str | None
    incumbent_talent_id: UUID | None
    vacancy_risk: bool
    is_active: bool
    version: int
    created_at: datetime
    updated_at: datetime


class NominationRead(DomainSchema):
    id: UUID
    position_id: UUID
    talent_id: UUID | None
    readiness: ReadinessLevel
    source_type: NominationSource
    manual_input: str | None
    nomination_note: str | None
    cross_gb: bool
    sort_order: int
    status: str
    created_at: datetime
    updated_at: datetime


class CalibrationResultRead(DomainSchema):
    id: UUID
    position_id: UUID
    talent_id: UUID
    calibration_year: int
    ready_now_result: str | None
    ready_2_3_result: str | None
    ready_3_5_result: str | None
    development_action: str | None
    meeting_status: str
    version: int
    updated_at: datetime
