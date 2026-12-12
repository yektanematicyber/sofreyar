from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    id: int
    title: str
    message: str
    notification_type: str
    item_ids: list[int]
    reference_date: date
    is_read: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationListResponse(BaseModel):
    unread_count: int
    items: list[NotificationOut]


class NotificationReadAllResponse(BaseModel):
    updated: int
