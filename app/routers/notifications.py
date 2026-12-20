from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import User
from app.schemas.error import error_responses
from app.schemas.notification import (
    NotificationListResponse,
    NotificationOut,
    NotificationReadAllResponse,
)
from app.services.notification_service import (
    list_user_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get(
    "",
    response_model=NotificationListResponse,
    status_code=status.HTTP_200_OK,
    responses=error_responses((401, "UNAUTHORIZED", "احراز هویت نامعتبر است.")),
)
def get_notifications(
    unread_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lists the current user's expiry notifications and unread count."""
    items, unread_count = list_user_notifications(
        db, current_user.id, unread_only=unread_only
    )
    return NotificationListResponse(unread_count=unread_count, items=items)


@router.post(
    "/read-all",
    response_model=NotificationReadAllResponse,
    status_code=status.HTTP_200_OK,
    responses=error_responses((401, "UNAUTHORIZED", "احراز هویت نامعتبر است.")),
)
def read_all_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Marks all of the current user's notifications as read."""
    updated = mark_all_notifications_read(db, current_user.id)
    return NotificationReadAllResponse(updated=updated)


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationOut,
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "NOTIFICATION_NOT_FOUND", "اعلان مورد نظر یافت نشد."),
    ),
)
def read_notification(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Marks a single notification owned by the current user as read."""
    return mark_notification_read(db, current_user.id, notification_id)
