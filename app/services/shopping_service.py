import logging

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.exceptions import (
    InvalidRequestException,
    RecipeNotFoundException,
    ShoppingItemExistsException,
    ShoppingItemNotFoundException,
)
from app.llm.validator import normalize_persian_text
from app.models import Recipe, ShoppingItem
from app.schemas.shopping_list import ShoppingItemCreate, ShoppingItemUpdate

logger = logging.getLogger("safreyar.shopping")


def normalize_shopping_name(name: str) -> str:
    """Reuses the shared Persian/Arabic/ZWNJ/whitespace normalizer from app.llm.validator."""
    return normalize_persian_text(name)


def list_shopping_items(
    db: Session,
    user_id: int,
    include_checked: bool = True,
) -> list[ShoppingItem]:
    """Returns shopping list items ordered with unchecked first, then checked, then created_at."""
    stmt = select(ShoppingItem).where(ShoppingItem.user_id == user_id)
    if not include_checked:
        stmt = stmt.where(ShoppingItem.is_checked.is_(False))
    stmt = stmt.order_by(
        ShoppingItem.is_checked.asc(),
        ShoppingItem.created_at.asc(),
        ShoppingItem.id.asc(),
    )
    return list(db.scalars(stmt).all())


def get_user_shopping_item(
    db: Session,
    user_id: int,
    item_id: int,
) -> ShoppingItem:
    """Fetches a shopping item owned by the current user or raises 404."""
    stmt = select(ShoppingItem).where(
        ShoppingItem.id == item_id,
        ShoppingItem.user_id == user_id,
    )
    item = db.scalar(stmt)
    if item is None:
        raise ShoppingItemNotFoundException()
    return item


def create_shopping_item(
    db: Session,
    user_id: int,
    data: ShoppingItemCreate,
) -> ShoppingItem:
    """Creates a new shopping list item, enforcing DB uniqueness per user."""
    normalized = normalize_shopping_name(data.name)
    if not normalized:
        raise InvalidRequestException("نام ماده غذایی معتبر نیست.")

    item = ShoppingItem(
        user_id=user_id,
        name=data.name,
        normalized_name=normalized,
        quantity=data.quantity,
        unit=data.unit,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as err:
        db.rollback()
        raise ShoppingItemExistsException() from err
    db.refresh(item)
    return item


def update_shopping_item(
    db: Session,
    user_id: int,
    item_id: int,
    data: ShoppingItemUpdate,
) -> ShoppingItem:
    """Partially updates an owned shopping item using exclude_unset=True."""
    item = get_user_shopping_item(db, user_id, item_id)
    updates = data.model_dump(exclude_unset=True)

    new_quantity = updates["quantity"] if "quantity" in updates else item.quantity
    new_unit = updates["unit"] if "unit" in updates else item.unit
    if (new_quantity is None) != (new_unit is None):
        raise InvalidRequestException(
            "مقدار و واحد باید با هم وارد شوند یا هر دو خالی باشند."
        )

    if "name" in updates:
        new_name = updates["name"]
        normalized = normalize_shopping_name(new_name)
        if not normalized:
            raise InvalidRequestException("نام ماده غذایی معتبر نیست.")
        item.name = new_name
        item.normalized_name = normalized

    if "quantity" in updates:
        item.quantity = updates["quantity"]
    if "unit" in updates:
        item.unit = updates["unit"]
    if "is_checked" in updates:
        item.is_checked = updates["is_checked"]

    try:
        db.commit()
    except IntegrityError as err:
        db.rollback()
        raise ShoppingItemExistsException() from err
    db.refresh(item)
    return item


def delete_shopping_item(
    db: Session,
    user_id: int,
    item_id: int,
) -> None:
    """Deletes an owned shopping list item."""
    item = get_user_shopping_item(db, user_id, item_id)
    db.delete(item)
    db.commit()


def delete_checked_items(db: Session, user_id: int) -> int:
    """Deletes all checked items for the current user and returns deleted count."""
    stmt = (
        delete(ShoppingItem)
        .where(
            ShoppingItem.user_id == user_id,
            ShoppingItem.is_checked.is_(True),
        )
    )
    result = db.execute(stmt)
    db.commit()
    return int(result.rowcount or 0)


def add_missing_from_recipe(
    db: Session,
    user_id: int,
    recipe_id: int,
) -> tuple[list[ShoppingItem], list[str]]:
    """Adds missing ingredients from a user's saved recipe in a single transaction."""
    recipe = db.scalar(
        select(Recipe).where(
            Recipe.id == recipe_id,
            Recipe.user_id == user_id,
        )
    )
    if recipe is None:
        raise RecipeNotFoundException()

    existing_norms = set(
        db.scalars(
            select(ShoppingItem.normalized_name).where(
                ShoppingItem.user_id == user_id
            )
        ).all()
    )

    added_items: list[ShoppingItem] = []
    skipped: list[str] = []

    for raw_name in recipe.missing or []:
        trimmed = " ".join(str(raw_name).strip().split())
        if not trimmed:
            continue
        if len(trimmed) > 100:
            trimmed = trimmed[:100].rstrip()

        norm = normalize_shopping_name(trimmed)
        if not norm or norm in existing_norms:
            skipped.append(trimmed)
            continue

        item = ShoppingItem(
            user_id=user_id,
            name=trimmed,
            normalized_name=norm,
            quantity=None,
            unit=None,
            source_recipe_id=recipe.id,
        )
        db.add(item)
        existing_norms.add(norm)
        added_items.append(item)

    if added_items:
        try:
            db.commit()
        except IntegrityError as err:
            db.rollback()
            raise ShoppingItemExistsException() from err
        for item in added_items:
            db.refresh(item)

    return added_items, skipped
