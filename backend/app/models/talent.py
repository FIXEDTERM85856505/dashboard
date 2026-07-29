from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.calibration_result import CalibrationResult
    from app.models.nomination import Nomination
    from app.models.position import Position
    from app.models.talent_assessment import TalentAssessment


class Talent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "talent"
    __table_args__ = (
        UniqueConstraint("employee_ref", name="uq_talent_employee_ref"),
    )

    employee_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    age: Mapped[str | None] = mapped_column(String(30), nullable=True)
    successor_no: Mapped[str | None] = mapped_column(String(20), nullable=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    org_unit: Mapped[str | None] = mapped_column(String(160), nullable=True)
    grade: Mapped[str | None] = mapped_column(String(40), nullable=True)
    division: Mapped[str | None] = mapped_column(String(50), nullable=True)
    function_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    location: Mapped[str | None] = mapped_column(String(80), nullable=True)
    performance: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tp_info: Mapped[str | None] = mapped_column(String(50), nullable=True)
    tp_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_position_since: Mapped[date | None] = mapped_column(Date, nullable=True)
    retirement_countdown: Mapped[str | None] = mapped_column(String(30), nullable=True)
    tenure_count: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_unstable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    key_to_retain: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    performance_check: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    tenure_check: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    retirement_check: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    career_element_check: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    working_history: Mapped[str | None] = mapped_column(Text, nullable=True)
    position_nomination: Mapped[str | None] = mapped_column(Text, nullable=True)
    readiness_recommendation: Mapped[str | None] = mapped_column(
        String(30), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    incumbent_positions: Mapped[list[Position]] = relationship(
        back_populates="incumbent",
        foreign_keys="Position.incumbent_talent_id",
    )
    nominations: Mapped[list[Nomination]] = relationship(back_populates="talent")
    calibration_results: Mapped[list[CalibrationResult]] = relationship(
        back_populates="talent"
    )
    assessment: Mapped[TalentAssessment | None] = relationship(
        back_populates="talent",
        cascade="all, delete-orphan",
        single_parent=True,
    )
