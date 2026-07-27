from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.calibration_readiness_tracking import CalibrationReadinessTracking
    from app.models.position import Position
    from app.models.talent import Talent


class CalibrationResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "calibration_result"
    __table_args__ = (
        UniqueConstraint(
            "position_id",
            "talent_id",
            "calibration_year",
            name="uq_calibration_position_talent_year",
        ),
        CheckConstraint(
            "calibration_year BETWEEN 2000 AND 2100",
            name="year_range",
        ),
        CheckConstraint(
            "meeting_status IN ('DRAFT', 'SUBMITTED', 'REOPENED')",
            name="meeting_status",
        ),
    )

    position_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("position.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    talent_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("talent.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    calibration_year: Mapped[int] = mapped_column(Integer, nullable=False)
    ready_now_result: Mapped[str | None] = mapped_column(Text, nullable=True)
    ready_2_3_result: Mapped[str | None] = mapped_column(Text, nullable=True)
    ready_3_5_result: Mapped[str | None] = mapped_column(Text, nullable=True)
    development_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    meeting_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="DRAFT",
        server_default=text("'DRAFT'"),
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    updated_by: Mapped[str | None] = mapped_column(String(160), nullable=True)

    position: Mapped[Position] = relationship(back_populates="calibration_results")
    talent: Mapped[Talent] = relationship(back_populates="calibration_results")
    readiness_tracking: Mapped[list[CalibrationReadinessTracking]] = relationship(
        back_populates="calibration_result",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
    )
