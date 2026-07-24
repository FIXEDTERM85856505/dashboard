from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.calibration_result import CalibrationResult
    from app.models.nomination import Nomination
    from app.models.talent import Talent


class Position(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "position"
    __table_args__ = (
        UniqueConstraint("position_code", name="uq_position_position_code"),
    )

    position_code: Mapped[str] = mapped_column(String(120), nullable=False)
    position_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    position_level: Mapped[str | None] = mapped_column(String(40), nullable=True)
    division: Mapped[str] = mapped_column(String(50), nullable=False)
    function_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    location: Mapped[str | None] = mapped_column(String(80), nullable=True)
    incumbent_talent_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "talent.id",
            name="fk_position_incumbent_talent_id_talent",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )
    incumbent_name_snapshot: Mapped[str | None] = mapped_column(String(160), nullable=True)
    vacancy_risk: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    vacancy_triggers: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_timeline: Mapped[str | None] = mapped_column(String(100), nullable=True)
    span_of_control: Mapped[int | None] = mapped_column(Integer, nullable=True)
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

    incumbent: Mapped[Talent | None] = relationship(
        back_populates="incumbent_positions",
        foreign_keys=[incumbent_talent_id],
    )
    nominations: Mapped[list[Nomination]] = relationship(
        back_populates="position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    calibration_results: Mapped[list[CalibrationResult]] = relationship(
        back_populates="position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
