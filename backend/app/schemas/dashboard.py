from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import NominationSource, ReadinessLevel
from app.schemas.rules import RuleResult


class DashboardSummary(BaseModel):
    total_successors: int
    total_positions: int
    positions_with_two_successors: int
    positions_with_two_successors_percentage: float
    positions_with_ready_now_successor: int
    positions_with_ready_now_successor_percentage: float
    positions_with_cross_gb_successor: int
    positions_with_cross_gb_successor_percentage: float


class NominationSummary(BaseModel):
    id: UUID
    talent_id: UUID | None
    display_name: str | None
    source_type: NominationSource
    manual_input: str | None
    cross_gb: bool
    readiness: ReadinessLevel
    nomination_note: str | None
    sort_order: int
    version: int


class ReadinessGroups(BaseModel):
    ready_now: list[NominationSummary] = Field(default_factory=list)
    ready_2_3_years: list[NominationSummary] = Field(default_factory=list)
    ready_3_plus_years: list[NominationSummary] = Field(default_factory=list)


class PositionListItem(BaseModel):
    id: UUID
    position_code: str
    position_name: str | None
    position_level: str | None
    division: str
    function_name: str | None
    location: str | None
    incumbent_talent_id: UUID | None
    incumbent_name: str | None
    vacancy_risk: bool
    version: int
    nominations: ReadinessGroups
    reminders: list[RuleResult] = Field(default_factory=list)


class PositionFlagUpdate(BaseModel):
    vacancy_risk: bool
    version: int = Field(ge=1)


class PositionPage(BaseModel):
    items: list[PositionListItem]
    total: int
    page: int
    page_size: int
    total_pages: int
