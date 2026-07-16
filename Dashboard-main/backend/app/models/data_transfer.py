from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ImportBatch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "import_batch"
    __table_args__ = (
        Index("uq_import_batch_token_hash", "token_hash", unique=True),
    )

    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    preview_payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    result_summary: Mapped[dict[str, object] | None] = mapped_column(
        JSONB, nullable=True
    )
    created_by: Mapped[str] = mapped_column(String(160), nullable=False)


class ImportRowSource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "import_row_source"

    batch_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("import_batch.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sheet_name: Mapped[str] = mapped_column(String(80), nullable=False)
    source_row: Mapped[int] = mapped_column(Integer, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), nullable=False
    )
    action: Mapped[str] = mapped_column(String(20), nullable=False)


class ExportEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "export_event"

    filter_params: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[str] = mapped_column(String(160), nullable=False)
