
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    JSON,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.pantry_item import utc_now_naive

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


class Notification(Base):
    """SQLAlchemy model representing an expiry alert notification for a user."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # expiry_2_days or expiry_1_day
    notification_type: Mapped[str] = mapped_column(String(30), nullable=False)
    # Pantry item IDs included in the grouped alert
    item_ids: Mapped[list[int]] = mapped_column(JSON_TYPE, nullable=False, default=list)
    reference_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_read: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "notification_type",
            "reference_date",
            name="uq_user_notification_type_date",
        ),
    )
