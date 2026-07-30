from datetime import date
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import ReadinessLevel


class TalentAdminNominationRead(BaseModel):
    position_id: UUID
    position_code: str
    position_name: str | None
    readiness: ReadinessLevel
    nomination_note: str | None


class TalentAdminCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_ref: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=160)
    grade: str | None = Field(default=None, max_length=40)
    division: str | None = Field(default=None, max_length=50)
    function_name: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=80)
    performance: str | None = Field(default=None, max_length=20)
    tp_info: str | None = Field(default=None, max_length=50)
    tp_year: int | None = Field(default=None, ge=1900, le=2100)
    current_position_since: date | None = None
    retirement_countdown: str | None = Field(default=None, max_length=30)
    tenure_count: str | None = Field(default=None, max_length=30)
    is_unstable: bool | None = None
    key_to_retain: bool | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def normalize_values(self) -> Self:
        self.employee_ref = self.employee_ref.strip().upper()
        self.display_name = self.display_name.strip()
        if not self.employee_ref:
            raise ValueError("employee_ref 不能为空。")
        if not self.display_name:
            raise ValueError("display_name 不能为空。")
        for field_name in (
            "grade",
            "division",
            "function_name",
            "location",
            "performance",
            "tp_info",
            "retirement_countdown",
            "tenure_count",
        ):
            value = getattr(self, field_name)
            if value is not None:
                setattr(self, field_name, value.strip() or None)
        return self


class TalentAdminPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    display_name: str | None = Field(default=None, max_length=160)
    grade: str | None = Field(default=None, max_length=40)
    division: str | None = Field(default=None, max_length=50)
    function_name: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=80)
    performance: str | None = Field(default=None, max_length=20)
    tp_info: str | None = Field(default=None, max_length=50)
    tp_year: int | None = Field(default=None, ge=1900, le=2100)
    current_position_since: date | None = None
    retirement_countdown: str | None = Field(default=None, max_length=30)
    tenure_count: str | None = Field(default=None, max_length=30)
    is_unstable: bool | None = None
    key_to_retain: bool | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def normalize_values(self) -> Self:
        for field_name in (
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
            if field_name not in self.model_fields_set:
                continue
            value = getattr(self, field_name)
            if field_name == "display_name" and (value is None or not value.strip()):
                raise ValueError("display_name 不能为空。")
            if value is not None:
                setattr(self, field_name, value.strip() or None)
        return self


class TalentAdminRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_ref: str | None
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
    is_active: bool
    version: int
    talent_card_available: bool = False
    nominations: list[TalentAdminNominationRead] = Field(default_factory=list)


class TalentAdminPage(BaseModel):
    items: list[TalentAdminRead]
    total: int
    page: int
    page_size: int
    total_pages: int


class SuccessorPoolTalentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    successor_no: str
    display_name: str
    function_name: str | None
    org_unit: str | None
    grade: str | None
    readiness_level: ReadinessLevel | None
    cross_gb: bool
    cross_function: bool
    position_nomination: str | None


class TalentCardPdfExportRequest(BaseModel):
    talent_ids: list[UUID] = Field(min_length=1, max_length=100)
    year: int = Field(ge=2000, le=2100)

    @model_validator(mode="after")
    def require_unique_talents(self) -> Self:
        if len(set(self.talent_ids)) != len(self.talent_ids):
            raise ValueError("talent_ids 不能重复。")
        return self
