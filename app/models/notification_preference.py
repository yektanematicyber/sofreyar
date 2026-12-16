from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.pantry_item import utc_now_naive

if TYPE_CHECKING:
    from app.models.user import User


class UserNotificationPreference(Base):
    """Per-user expiry notification preference settings (preferences only)."""

    __tablename__ = "user_notification_preferences"
    __table_args__ = (
        CheckConstraint(
            "days_before_expiry >= 1 AND days_before_expiry <= 7",
            name="ck_notification_pref_days_range",
        ),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    expiry_alert_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )
    days_before_expiry: Mapped[int] = mapped_column(
        Integer,
        default=3,
        server_default="3",
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        onupdate=utc_now_naive,
        nullable=False,
    )

    user: Mapped["User"] = relationship("User", back_populates="notification_preference")
