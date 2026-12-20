from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.pantry_item import utc_now_naive


class UserHealthProfile(Base):
    """Per-user body metrics and nutrition goal for BMI and meal-plan generation."""

    __tablename__ = "user_health_profiles"
    __table_args__ = (
        CheckConstraint(
            "height_cm >= 100 AND height_cm <= 250",
            name="ck_health_profile_height_range",
        ),
        CheckConstraint(
            "weight_kg >= 30 AND weight_kg <= 300",
            name="ck_health_profile_weight_range",
        ),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    gender: Mapped[str | None] = mapped_column(String(16), nullable=True)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_cm: Mapped[float] = mapped_column(Float, nullable=False)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    activity_level: Mapped[str] = mapped_column(String(20), nullable=False)
    goal: Mapped[str] = mapped_column(String(20), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        onupdate=utc_now_naive,
        nullable=False,
    )

    user: Mapped["User"] = relationship("User", back_populates="health_profile")
