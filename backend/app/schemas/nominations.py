from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.models.enums import NominationSource, ReadinessLevel
from app.schemas.rules import RuleResult


class TalentSearchItem(BaseModel):
    id: UUID
    display_name: str
    division: str | None
    function_name: str | None
    location: str | None
    associated_position_count: int


class NominationCreate(BaseModel):
    readiness: ReadinessLevel
    source_type: NominationSource
    talent_id: UUID | None = None
    manual_input: str | None = Field(default=None, max_length=500)
    nomination_note: str | None = Field(default=None, max_length=2000)
    sort_order: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def validate_source_fields(self) -> Self:
        if self.manual_input is not None:
            self.manual_input = self.manual_input.strip()
        if self.nomination_note is not None:
            self.nomination_note = self.nomination_note.strip() or None

        if self.source_type == NominationSource.DROPDOWN:
            if self.talent_id is None or self.manual_input is not None:
                raise ValueError("下拉提名必须且只能关联人才。")
        elif self.talent_id is not None or not self.manual_input:
            raise ValueError("手工提名必须包含非空手工内容且不能关联人才。")
        return self


class NominationPatch(BaseModel):
    version: int = Field(ge=1)
    position_id: UUID | None = None
    readiness: ReadinessLevel | None = None
    manual_input: str | None = Field(default=None, max_length=500)
    nomination_note: str | None = Field(default=None, max_length=2000)
    cross_gb: bool = False
    cross_function: bool = False
    sort_order: int | None = Field(default=None, ge=1)
    calibration_year: int | None = Field(default=None, ge=2000, le=2100)

    @model_validator(mode="after")
    def normalize_text(self) -> Self:
        fields_set = self.model_fields_set
        if "manual_input" in fields_set:
            if self.manual_input is None or not self.manual_input.strip():
                raise ValueError("手工内容不能为空。")
            self.manual_input = self.manual_input.strip()
        if "nomination_note" in fields_set and self.nomination_note is not None:
            self.nomination_note = self.nomination_note.strip() or None
        return self


class NominationMutationRead(BaseModel):
    id: UUID
    position_id: UUID
    talent_id: UUID | None
    display_name: str | None
    readiness: ReadinessLevel
    source_type: NominationSource
    manual_input: str | None
    nomination_note: str | None
    cross_gb: bool
    cross_function: bool
    sort_order: int
    version: int
    reminders: list[RuleResult] = Field(default_factory=list)
