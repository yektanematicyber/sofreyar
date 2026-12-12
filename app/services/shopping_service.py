
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import PantryItem


UNIT_MAP = {
    "گرم": ("g", 1),
    "g": ("g", 1),
    "gr": ("g", 1),
    "کیلوگرم": ("g", 1000),
    "کیلو": ("g", 1000),
    "kg": ("g", 1000),

    "میلی لیتر": ("ml", 1),
    "میلی‌لیتر": ("ml", 1),
    "ml": ("ml", 1),
    "لیتر": ("ml", 1000),
    "l": ("ml", 1000),

    "عدد": ("عدد", 1),
    "دانه": ("عدد", 1),
    "pcs": ("عدد", 1),
    "piece": ("عدد", 1),
}


def normalize_name(name: str) -> str:
    return " ".join(name.strip().lower().split())


def convert_to_base(amount: float, unit: str):
    normalized_unit = unit.strip().lower()
    canonical, factor = UNIT_MAP.get(
        normalized_unit,
        (normalized_unit, 1),
    )
    return canonical, amount * factor, factor


def get_user_pantry(db: Session, user_id: int):
    stmt = (
        select(PantryItem)
        .options(joinedload(PantryItem.ingredient))
        .where(PantryItem.user_id == user_id)
    )
    return list(db.scalars(stmt).all())


def calculate_missing_ingredients(
    recipe_ingredients: list[dict],
    pantry_items: list[PantryItem],
) -> list[dict]:

    available = {}

    # جمع مقدار مواد موجود در انبار
    for item in pantry_items:
        name = normalize_name(item.ingredient.name)
        unit, quantity, _ = convert_to_base(
            item.quantity,
            item.unit,
        )

        key = (name, unit)
        available[key] = available.get(key, 0) + quantity

    missing = []

    # مقایسه مواد دستور غذا با انبار
    for ingredient in recipe_ingredients:
        name = normalize_name(str(ingredient["name"]))
        amount = float(ingredient["amount"])
        original_unit = str(ingredient["unit"])

        unit, required_base, factor = convert_to_base(
            amount,
            original_unit,
        )

        key = (name, unit)
        current_base = available.get(key, 0)

        shortage_base = max(required_base - current_base, 0)

        if shortage_base > 0:
            missing.append({
                "name": ingredient["name"],
                "amount": round(shortage_base / factor, 2),
                "unit": original_unit,
            })

        # مقدار مصرف‌شده از انبار را برای مواد تکراری کم می‌کنیم
        available[key] = max(current_base - required_base, 0)

    return missing


def create_shopping_list(
    db: Session,
    user_id: int,
    recipe,
) -> list[dict]:

    pantry_items = get_user_pantry(db, user_id)

    return calculate_missing_ingredients(
        recipe.ingredients,
        pantry_items,
    )
