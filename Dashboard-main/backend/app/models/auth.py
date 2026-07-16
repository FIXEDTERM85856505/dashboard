from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, Enum as SQLAlchemyEnum, ForeignKey, String, text
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import UserRole
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.position import Position


class AppUser(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "app_user"

    subject: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    roles: Mapped[list[AppUserRole]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    position_access: Mapped[list[UserPositionAccess]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class AppUserRole(Base):
    __tablename__ = "app_user_role"

    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("app_user.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role: Mapped[UserRole] = mapped_column(
        SQLAlchemyEnum(UserRole, name="user_role", native_enum=True),
        primary_key=True,
    )

    user: Mapped[AppUser] = relationship(back_populates="roles")


class UserPositionAccess(Base):
    __tablename__ = "user_position_access"

    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("app_user.id", ondelete="CASCADE"),
        primary_key=True,
    )
    position_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("position.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    user: Mapped[AppUser] = relationship(back_populates="position_access")
    position: Mapped[Position] = relationship()
