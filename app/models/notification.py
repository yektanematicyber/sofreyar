
from datetime import datetime

from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Date,
    DateTime,
    Boolean,
    ForeignKey,
    JSON,
    UniqueConstraint,
)

from app.database import Base


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)

    # expiry_2_days یا expiry_1_day
    notification_type = Column(String(30), nullable=False)

    # شناسه مواد غذایی قرارگرفته در اعلان گروهی
    item_ids = Column(JSON, nullable=False, default=list)

    # تاریخ اجرای بررسی روزانه
    reference_date = Column(Date, nullable=False)


    created_at = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )

    # جلوگیری از ساخت اعلان تکراری برای یک کاربر،
    # یک نوع هشدار و یک روز مشخص
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "notification_type",
            "reference_date",
            name="uq_user_notification_type_date",
        ),
    )
