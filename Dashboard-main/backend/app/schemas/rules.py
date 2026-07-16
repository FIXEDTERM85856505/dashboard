from typing import Any, Literal

from pydantic import BaseModel, Field


RuleStatus = Literal["MEET", "NOT_MEET", "WARNING", "NOT_AVAILABLE"]
RuleSeverity = Literal["info", "warning", "error"]


class RuleResult(BaseModel):
    code: str
    label: str
    status: RuleStatus
    severity: RuleSeverity
    message: str
    params: dict[str, Any] = Field(default_factory=dict)
