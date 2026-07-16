from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.talent import Talent


class TalentAssessment(TimestampMixin, Base):
    __tablename__ = "talent_assessment"

    talent_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("talent.id", ondelete="CASCADE"),
        primary_key=True,
    )
    competency_leadership: Mapped[str | None] = mapped_column(Text, nullable=True)
    potential_willingness: Mapped[str | None] = mapped_column(Text, nullable=True)
    mobility_check: Mapped[str | None] = mapped_column(Text, nullable=True)
    cross_division: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cross_function: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    international_experience: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    leadership_experience: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    project_experience: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    movement_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    talent: Mapped[Talent] = relationship(back_populates="assessment")
