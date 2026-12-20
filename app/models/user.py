from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.pantry_item import utc_now_naive

if TYPE_CHECKING:
    from app.models.health_profile import UserHealthProfile
    from app.models.meal_plan import MealPlan
    from app.models.notification_preference import UserNotificationPreference
    from app.models.password_reset_token import PasswordResetToken
    from app.models.recipe import Recipe
    from app.models.revoked_token import RevokedToken
    from app.models.saved_recipe import SavedRecipe
    from app.models.user_allergy import UserAllergy


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_email_lower", text("lower(email)"), unique=True),
        Index(
            "ix_users_username_lower",
            text("lower(username)"),
            unique=True,
            postgresql_where=text("username IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    username: Mapped[str | None] = mapped_column(
        String(20),
        unique=True,
        index=True,
        nullable=True,
    )

    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )

    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    token_version: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        nullable=False,
    )

    recipes: Mapped[list["Recipe"]] = relationship(
        "Recipe",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    password_reset_tokens: Mapped[list["PasswordResetToken"]] = relationship(
        "PasswordResetToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    revoked_tokens: Mapped[list["RevokedToken"]] = relationship(
        "RevokedToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    allergies: Mapped[list["UserAllergy"]] = relationship(
        "UserAllergy",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    saved_recipes: Mapped[list["SavedRecipe"]] = relationship(
        "SavedRecipe",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    notification_preference: Mapped["UserNotificationPreference | None"] = relationship(
        "UserNotificationPreference",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    health_profile: Mapped["UserHealthProfile | None"] = relationship(
        "UserHealthProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    meal_plans: Mapped[list["MealPlan"]] = relationship(
        "MealPlan",
        back_populates="user",
        cascade="all, delete-orphan",
    )
