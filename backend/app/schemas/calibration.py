from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.models.enums import ReadinessLevel
from app.schemas.rules import RuleResult


class CalibrationPosition(BaseModel):
    id: UUID
    position_code: str
    position_name: str | None
    position_level: str | None
    division: str
    function_name: str | None
    location: str | None
    span_of_control: int | None
    version: int


class CalibrationTalent(BaseModel):
    id: UUID
    display_name: str
    grade: str | None
    division: str | None
    function_name: str | None
    location: str | None
    performance: str | None
    tp_info: str | None
    tp_year: int | None
    current_position_since: date | None
    retirement_countdown: str | None
    tenure_count: str | None
    is_unstable: bool | None
    key_to_retain: bool | None
    version: int


class TalentCardTalentData(BaseModel):
    version: int = Field(ge=1)
    display_name: str | None = Field(default=None, max_length=160)
    grade: str | None = Field(default=None, max_length=40)
    division: str | None = Field(default=None, max_length=50)
    function_name: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=80)
    performance: str | None = Field(default=None, max_length=20)
    tp_info: str | None = Field(default=None, max_length=50)
    tp_year: int | None = Field(default=None, ge=2000, le=2100)
    current_position_since: date | None = None
    retirement_countdown: str | None = Field(default=None, max_length=30)
    tenure_count: str | None = Field(default=None, max_length=30)
    is_unstable: bool | None = None
    key_to_retain: bool | None = None

    @model_validator(mode="after")
    def normalize_text(self) -> Self:
        for field in (
            "display_name",
            "grade",
            "division",
            "function_name",
            "location",
            "performance",
            "tp_info",
            "retirement_countdown",
            "tenure_count",
        ):
            value = getattr(self, field)
            if value is not None:
                setattr(self, field, value.strip() or None)
        if "display_name" in self.model_fields_set and not self.display_name:
            raise ValueError("display_name 不能为空。")
        if "division" in self.model_fields_set and not self.division:
            raise ValueError("division 不能为空。")
        return self


class TalentCardPositionData(BaseModel):
    version: int = Field(ge=1)
    position_name: str | None = Field(default=None, max_length=200)
    position_level: str | None = Field(default=None, max_length=40)
    division: str | None = Field(default=None, max_length=50)
    function_name: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=80)
    span_of_control: int | None = Field(default=None, ge=0, le=100000)

    @model_validator(mode="after")
    def normalize_text(self) -> Self:
        for field in (
            "position_name",
            "position_level",
            "division",
            "function_name",
            "location",
        ):
            value = getattr(self, field)
            if value is not None:
                setattr(self, field, value.strip() or None)
        if "division" in self.model_fields_set and not self.division:
            raise ValueError("division 不能为空。")
        return self


class CalibrationNomination(BaseModel):
    id: UUID
    readiness: ReadinessLevel
    nomination_note: str | None
    cross_gb: bool
    status: str
    version: int


class TalentCardNomination(BaseModel):
    id: UUID
    position_id: UUID
    position_code: str
    position_name: str | None
    division: str
    function_name: str | None
    location: str | None
    readiness: ReadinessLevel
    version: int


class AssessmentData(BaseModel):
    version: int = Field(ge=0)
    competency_leadership: str | None = Field(default=None, max_length=5000)
    potential_willingness: str | None = Field(default=None, max_length=5000)
    mobility_check: str | None = Field(default=None, max_length=5000)
    cross_division: bool | None = None
    cross_function: bool | None = None
    international_experience: bool | None = None
    leadership_experience: bool | None = None
    project_experience: bool | None = None
    movement_notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def normalize_text(self) -> Self:
        for field in (
            "competency_leadership",
            "potential_willingness",
            "mobility_check",
            "movement_notes",
        ):
            value = getattr(self, field)
            if value is not None:
                setattr(self, field, value.strip() or None)
        return self


class AssessmentRead(AssessmentData):
    version: int = 0
    updated_by: str | None = None
    updated_at: datetime | None = None


class CalibrationDraftData(BaseModel):
    version: int = Field(ge=0)
    ready_now_result: str | None = Field(default=None, max_length=5000)
    ready_2_3_result: str | None = Field(default=None, max_length=5000)
    ready_3_5_result: str | None = Field(default=None, max_length=5000)
    development_action: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def normalize_text(self) -> Self:
        for field in (
            "ready_now_result",
            "ready_2_3_result",
            "ready_3_5_result",
            "development_action",
        ):
            value = getattr(self, field)
            if value is not None:
                setattr(self, field, value.strip() or None)
        return self


class CalibrationDraftRead(CalibrationDraftData):
    id: UUID | None = None
    calibration_year: int
    meeting_status: str = "DRAFT"
    version: int = 0
    updated_by: str | None = None
    updated_at: datetime | None = None


class TalentCardSaveData(BaseModel):
    talent: TalentCardTalentData | None = None
    position: TalentCardPositionData | None = None
    assessment: AssessmentData | None = None
    meeting_result: CalibrationDraftData | None = None

    @model_validator(mode="after")
    def require_update(self) -> Self:
        if all(
            value is None
            for value in (
                self.talent,
                self.position,
                self.assessment,
                self.meeting_result,
            )
        ):
            raise ValueError("至少需要提交一个 Talent Card 更新区域。")
        return self


class CalibrationLifecycleRequest(BaseModel):
    version: int = Field(ge=1)


class CalibrationCheck(BaseModel):
    code: str
    label: str
    status: Literal["NOT_AVAILABLE"] = "NOT_AVAILABLE"


class CalibrationDetailRead(BaseModel):
    position: CalibrationPosition
    talent: CalibrationTalent
    nominations: list[CalibrationNomination]
    talent_nominations: list[TalentCardNomination] = Field(default_factory=list)
    assessment: AssessmentRead
    checks: list[RuleResult]
    meeting_result: CalibrationDraftRead
