from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


PreviewAction = Literal["ADD", "UPDATE", "CONFLICT", "ERROR"]


class ExcelPreviewRow(BaseModel):
    sheet: str
    row: int
    entity_type: str
    entity_key: str
    action: PreviewAction
    code: str | None = None
    message: str | None = None
    normalized: dict[str, object] = Field(default_factory=dict)


class ExcelPreviewResponse(BaseModel):
    batch_id: UUID
    preview_token: str
    file_sha256: str
    expires_at: datetime
    add_count: int
    update_count: int
    conflict_count: int
    error_count: int
    rows: list[ExcelPreviewRow]


class ExcelCommitRequest(BaseModel):
    preview_token: str = Field(min_length=32, max_length=256)
    file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ExcelCommitResponse(BaseModel):
    batch_id: UUID
    status: Literal["COMMITTED"]
    add_count: int
    update_count: int
    row_count: int
