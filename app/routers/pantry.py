from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Ingredient, PantryItem, User
from app.schemas.pantry_item import (
    PantryItemCreate,
    PantryItemOut,
    PantryItemUpdate,
)

from fastapi import UploadFile, File

from app.services.expiry_ocr import extract_expiry_date
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/pantry", tags=["Pantry"])


@router.post("", response_model=PantryItemOut, status_code=status.HTTP_201_CREATED)
def add_item(
    data: PantryItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ingredient = db.get(Ingredient, data.ingredient_id)
    if ingredient is None:
        raise HTTPException(status_code=404, detail="Ingredient not found")

    item = PantryItem(
        user_id=current_user.id,
        **data.model_dump(),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("", response_model=list[PantryItemOut])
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
        raise HTTPException(status_code=404, detail="Pantry item not found")
    return item


@router.patch("/{item_id}", response_model=PantryItemOut)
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


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = get_user_item(item_id, db, current_user.id)
    db.delete(item)
    db.commit()



@router.post("/{item_id}/scan-expiry")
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
        raise HTTPException(
            status_code=400,
            detail="Only JPG, PNG and WEBP images are allowed",
        )

    # خواندن تصویر
    image_bytes = image.file.read()

    # محدودیت حجم تصویر: 5 مگابایت
    if not image_bytes:
        raise HTTPException(
            status_code=400,
            detail="Image is empty",
        )

    if len(image_bytes) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail="Image size must be less than 5 MB",
        )

    try:
        result = extract_expiry_date(image_bytes)

    except Exception:
        import traceback

        print("\n========== OCR ERROR ==========")
        traceback.print_exc()
        ("================================\n")

        raise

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