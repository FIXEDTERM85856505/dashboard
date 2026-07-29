from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import NominationSource, ReadinessLevel
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.position import Position
    from app.models.talent import Talent


class Nomination(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "nomination"
    __table_args__ = (
        CheckConstraint(
            "(source_type = 'DROPDOWN' AND talent_id IS NOT NULL AND manual_input IS NULL) "
            "OR (source_type = 'MANUAL' AND talent_id IS NULL "
            "AND manual_input IS NOT NULL AND btrim(manual_input) <> '')",
            name="source_fields",
        ),
        Index(
            "uq_nomination_position_talent_readiness",
            "position_id",
            "talent_id",
            "readiness",
            unique=True,
            postgresql_where=text("talent_id IS NOT NULL AND is_deleted = false"),
        ),
    )

    position_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("position.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    talent_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("talent.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    readiness: Mapped[ReadinessLevel] = mapped_column(
        Enum(ReadinessLevel, name="readiness_level"),
        nullable=False,
    )
    source_type: Mapped[NominationSource] = mapped_column(
        Enum(NominationSource, name="nomination_source"),
        nullable=False,
    )
    manual_input: Mapped[str | None] = mapped_column(Text, nullable=True)
    nomination_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    position_mapping: Mapped[str | None] = mapped_column(Text, nullable=True)
    movement_year: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cross_gb: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    cross_function: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="DRAFT",
        server_default=text("'DRAFT'"),
    )
    created_by: Mapped[str] = mapped_column(String(160), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_by: Mapped[str | None] = mapped_column(String(160), nullable=True)

    position: Mapped[Position] = relationship(back_populates="nominations")
    talent: Mapped[Talent | None] = relationship(back_populates="nominations")
