import logging
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_user
from app.exceptions import (
    AppException,
    BadRequestException,
    IngredientNotFoundException,
    InvalidRequestException,
    PantryItemNotFoundException,
)
from app.llm.validator import normalize_persian_text
from app.models import Ingredient, PantryItem, User
from app.schemas.error import error_responses
from app.schemas.pantry_item import (
    PantryItemCreate,
    PantryItemOut,
    PantryItemUpdate,
)
from app.services.expiry_ocr import extract_expiry_date

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/pantry", tags=["Pantry"])


def _resolve_or_create_ingredient_by_name(
    db: Session,
    name: str,
    default_unit: str,
) -> Ingredient:
    normalized = normalize_persian_text(name)
    if not normalized:
        raise InvalidRequestException("نام ماده غذایی معتبر نیست.")

    existing = db.scalar(
        select(Ingredient).where(
            or_(
                Ingredient.normalized_name == normalized,
                Ingredient.name == name,
            )
        )
    )
    if existing is not None:
        return existing

    ingredient = Ingredient(name=name, default_unit=default_unit)
    db.add(ingredient)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(Ingredient).where(
                or_(
                    Ingredient.normalized_name == normalized,
                    Ingredient.name == name,
                )
            )
        )
        if existing is None:
            raise
        return existing
    return ingredient


@router.post(
    "",
    response_model=PantryItemOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر یا منقضی شده است."),
        (404, "INGREDIENT_NOT_FOUND", "ماده غذایی مورد نظر یافت نشد."),
        (422, "INVALID_REQUEST", "داده‌های ورودی یا واحد نامعتبر است."),
    ),
)
def add_item(
    data: PantryItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if data.ingredient_id is not None:
        ingredient = db.get(Ingredient, data.ingredient_id)
        if ingredient is None:
            raise IngredientNotFoundException()
    else:
        assert data.name is not None
        ingredient = _resolve_or_create_ingredient_by_name(db, data.name, data.unit)

    item = PantryItem(
        user_id=current_user.id,
        ingredient_id=ingredient.id,
        quantity=data.quantity,
        unit=data.unit,
        expiry_date=data.expiry_date,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    _ = item.ingredient
    return item


@router.get(
    "",
    response_model=list[PantryItemOut],
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر یا منقضی شده است."),
    ),
)
def list_items(
    sort: Literal["id", "expiry"] = Query(
        default="id",
        description="id: به ترتیب افزودن | expiry: نزدیک‌ترین تاریخ انقضا اول",
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    stmt = (
        select(PantryItem)
        .options(joinedload(PantryItem.ingredient))
        .where(PantryItem.user_id == current_user.id)
    )

    if sort == "expiry":
        stmt = stmt.order_by(
            PantryItem.expiry_date.asc().nulls_last(),
            PantryItem.id,
        )
    else:
        stmt = stmt.order_by(PantryItem.id)

    return list(db.scalars(stmt).all())


def get_user_item(
    item_id: int,
    db: Session,
    user_id: int,
) -> PantryItem:
    stmt = (
        select(PantryItem)
        .options(joinedload(PantryItem.ingredient))
        .where(
            PantryItem.id == item_id,
            PantryItem.user_id == user_id,
        )
    )
    item = db.scalar(stmt)
    if item is None:
        raise PantryItemNotFoundException()
    return item


@router.patch(
    "/{item_id}",
    response_model=PantryItemOut,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر یا منقضی شده است."),
        (404, "PANTRY_ITEM_NOT_FOUND", "آیتم مورد نظر در انبار یافت نشد."),
        (422, "INVALID_REQUEST", "داده‌های ورودی یا واحد نامعتبر است."),
    ),
)
def update_item(
    item_id: int,
    data: PantryItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = get_user_item(item_id, db, current_user.id)

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(item, field, value)

    db.commit()
    db.refresh(item)
    return item


@router.delete(
    "/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر یا منقضی شده است."),
        (404, "PANTRY_ITEM_NOT_FOUND", "آیتم مورد نظر در انبار یافت نشد."),
    ),
)
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = get_user_item(item_id, db, current_user.id)
    db.delete(item)
    db.commit()


@router.post(
    "/{item_id}/scan-expiry",
    responses=error_responses(
        (400, "INVALID_REQUEST", "فایل تصویر نامعتبر یا خالی است."),
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر یا منقضی شده است."),
        (404, "PANTRY_ITEM_NOT_FOUND", "آیتم مورد نظر در انبار یافت نشد."),
        (413, "PAYLOAD_TOO_LARGE", "حجم تصویر بیش از ۵ مگابایت است."),
    ),
)
def scan_expiry_date(
    item_id: int,
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # بررسی اینکه ماده غذایی متعلق به همین کاربر باشد
    item = get_user_item(item_id, db, current_user.id)

    # بررسی نوع فایل
    allowed_types = {
        "image/jpeg",
        "image/png",
        "image/webp",
    }

    if image.content_type not in allowed_types:
        raise BadRequestException("فقط تصاویر JPG، PNG و WEBP مجاز هستند.")

    # خواندن تصویر با سقف امن ۵ مگابایت + ۱ بایت برای جلوگیری از مصرف بی‌رویه حافظه
    max_image_bytes = 5 * 1024 * 1024
    image_bytes = image.file.read(max_image_bytes + 1)

    if not image_bytes:
        raise BadRequestException("فایل تصویر خالی است.")

    if len(image_bytes) > max_image_bytes:
        raise AppException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="حجم تصویر باید کمتر از ۵ مگابایت باشد.",
            error_code="PAYLOAD_TOO_LARGE",
        )

    try:
        result = extract_expiry_date(image_bytes)
    except ValueError as err:
        raise BadRequestException("فایل تصویر معتبر نیست یا قابل خواندن نبود.") from err
    except Exception as err:
        logger.exception("OCR extraction failed for pantry item_id=%d", item_id)
        raise AppException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="پردازش تصویر با خطا مواجه شد. لطفاً مجدداً تلاش کنید.",
            error_code="OCR_PROCESSING_FAILED",
        ) from err

    return {
        "item_id": item.id,
        "ingredient_name": item.ingredient.name,
        "recognized_text": result["recognized_text"],
        "date_candidates": result["date_candidates"],
        "expiry_date": result["expiry_date"],
        "message": (
            "Please review the extracted expiry date and confirm it manually."
        ),
    }