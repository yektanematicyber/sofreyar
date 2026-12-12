from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.exceptions import NotificationNotFoundException
from app.models import Notification, PantryItem

_ALERT_CONFIG: dict[int, tuple[str, str, str]] = {
    0: (
        "expiry_today",
        "هشدار انقضای امروز",
        "مواد غذایی زیر امروز منقضی می‌شوند: {items}",
    ),
    1: (
        "expiry_1_day",
        "هشدار انقضای فردا",
        "مواد غذایی زیر ۱ روز دیگر منقضی می‌شوند: {items}",
    ),
    2: (
        "expiry_2_days",
        "هشدار نزدیک شدن انقضا",
        "مواد غذایی زیر ۲ روز دیگر منقضی می‌شوند: {items}",
    ),
}


def generate_expiry_notifications(
    db: Session,
    reference_date: date | None = None,
) -> int:
    """Scans pantry items expiring in 0, 1, or 2 days and creates grouped daily alerts."""
    ref_date = reference_date or date.today()
    max_date = ref_date + timedelta(days=2)

    stmt = (
        select(PantryItem)
        .options(joinedload(PantryItem.ingredient))
        .where(
            PantryItem.expiry_date.is_not(None),
            PantryItem.expiry_date >= ref_date,
            PantryItem.expiry_date <= max_date,
        )
        .order_by(PantryItem.user_id.asc(), PantryItem.id.asc())
    )
    items = list(db.scalars(stmt).all())
    if not items:
        return 0

    grouped: dict[tuple[int, str], list[PantryItem]] = defaultdict(list)
    for item in items:
        if item.expiry_date is None:
            continue
        days_left = (item.expiry_date - ref_date).days
        config = _ALERT_CONFIG.get(days_left)
        if config is None:
            continue
        notif_type = config[0]
        grouped[(item.user_id, notif_type)].append(item)

    if not grouped:
        return 0

    existing_keys = set(
        db.execute(
            select(Notification.user_id, Notification.notification_type).where(
                Notification.reference_date == ref_date
            )
        ).all()
    )

    created_count = 0
    config_by_type = {cfg[0]: (cfg[1], cfg[2]) for cfg in _ALERT_CONFIG.values()}

    for (user_id, notif_type), user_items in grouped.items():
        if (user_id, notif_type) in existing_keys:
            continue

        title, msg_template = config_by_type[notif_type]
        names = [p.ingredient.name for p in user_items if p.ingredient is not None]
        item_ids = [p.id for p in user_items]
        message = msg_template.format(items="، ".join(names))

        notif = Notification(
            user_id=user_id,
            title=title,
            message=message,
            notification_type=notif_type,
            item_ids=item_ids,
            reference_date=ref_date,
            is_read=False,
        )
        try:
            with db.begin_nested():
                db.add(notif)
                db.flush()
            created_count += 1
        except IntegrityError:
            # Concurrent worker already inserted this daily grouped notification
            continue

    db.commit()
    return created_count


def list_user_notifications(
    db: Session,
    user_id: int,
    unread_only: bool = False,
) -> tuple[list[Notification], int]:
    """Lists user notifications newest-first along with total unread count."""
    unread_count = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )

    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    stmt = stmt.order_by(Notification.created_at.desc(), Notification.id.desc())

    items = list(db.scalars(stmt).all())
    return items, unread_count


def mark_notification_read(
    db: Session,
    user_id: int,
    notification_id: int,
) -> Notification:
    """Marks a single owned notification as read, or raises 404."""
    notif = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )
    if notif is None:
        raise NotificationNotFoundException()

    if not notif.is_read:
        notif.is_read = True
        db.commit()
        db.refresh(notif)
    return notif


def mark_all_notifications_read(db: Session, user_id: int) -> int:
    """Marks all unread notifications for the user as read and returns updated count."""
    stmt = (
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    result = db.execute(stmt)
    db.commit()
    return int(result.rowcount or 0)
