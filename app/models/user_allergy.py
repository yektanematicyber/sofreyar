from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.pantry_item import utc_now_naive

if TYPE_CHECKING:
    from app.models.user import User


class UserAllergy(Base):
    """Stores a normalized food sensitivity/allergy per user."""

    __tablename__ = "user_allergies"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "ingredient_name",
            name="uq_user_allergies_user_ingredient",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingredient_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        nullable=False,
    )

    user: Mapped["User"] = relationship("User", back_populates="allergies")
