from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ENUM as PostgreSQLEnum
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ReadinessLevel
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.calibration_result import CalibrationResult
    from app.models.position import Position


class CalibrationReadinessTracking(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "calibration_readiness_tracking"
    __table_args__ = (
        UniqueConstraint(
            "calibration_result_id",
            "readiness",
            name="uq_calibration_tracking_result_readiness",
        ),
        CheckConstraint(
            "movement_year IS NULL OR movement_year IN "
            "('2026', '2027', '2028', '2029', '2030', '2030_ONWARD')",
            name="movement_year",
        ),
    )

    calibration_result_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("calibration_result.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    readiness: Mapped[ReadinessLevel] = mapped_column(
        PostgreSQLEnum(ReadinessLevel, name="readiness_level", create_type=False),
        nullable=False,
    )
    next_step_development: Mapped[str | None] = mapped_column(Text, nullable=True)
    cross_gb: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cross_function: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    position_mapping_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("position.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    movement_year: Mapped[str | None] = mapped_column(String(20), nullable=True)
    follow_up_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    responsible: Mapped[str | None] = mapped_column(String(160), nullable=True)
    tracking_time: Mapped[str | None] = mapped_column(String(160), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(160), nullable=True)

    calibration_result: Mapped[CalibrationResult] = relationship(
        back_populates="readiness_tracking"
    )
    position_mapping: Mapped[Position | None] = relationship()
