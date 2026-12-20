import hashlib
import json
import logging
import os
from datetime import timedelta
from typing import Sequence

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.llm.config import get_llm_config
from app.llm.interface import (
    MealType,
    PantryItemInput,
    Recipe as LLMRecipe,
    TARGET_RECIPE_COUNT,
)
from app.llm.prompts import PROMPT_VERSION
from app.llm.validator import RULES_VERSION, validate_and_normalize_recipes
from app.models.pantry_item import PantryItem, utc_now_naive
from app.models.recipe import Recipe

logger = logging.getLogger("safreyar.cache")

# Configurable cache expiration in hours (default: 24.0 hours)
DEFAULT_CACHE_EXPIRE_HOURS = 24.0


def get_cache_expire_hours() -> float:
    try:
        return float(os.getenv("RECIPE_CACHE_EXPIRE_HOURS", str(DEFAULT_CACHE_EXPIRE_HOURS)))
    except (ValueError, TypeError):
        return DEFAULT_CACHE_EXPIRE_HOURS


def compute_recipe_cache_hash(
    user_id: int,
    meal_type: str,
    servings: int,
    pantry_items: Sequence[PantryItem],
    model_name: str | None = None,
    prompt_version: str | None = None,
    rules_version: str | None = None,
) -> str:
    """Computes a deterministic, collision-resistant SHA-256 cache key.

    Incorporates user_id, meal_type, servings, configured LLM model, prompt version,
    recommendation rules version, and normalized/sorted pantry inventory
    (including IDs, quantities, units, and expiry dates).
    """
    if model_name is None:
        model_name = get_llm_config().gemini_model
    if prompt_version is None:
        prompt_version = PROMPT_VERSION
    if rules_version is None:
        rules_version = RULES_VERSION

    normalized_items = []
    for item in pantry_items:
        ing_id = item.ingredient_id
        name = item.ingredient.name.strip().lower() if item.ingredient else ""
        quantity = round(float(item.quantity), 4)
        unit = item.unit.strip().lower()
        expiry = item.expiry_date.isoformat() if item.expiry_date else "none"
        normalized_items.append((ing_id, name, quantity, unit, expiry))

    # Sort deterministically by ingredient_id, then name, then unit
    normalized_items.sort(key=lambda x: (x[0], x[1], x[3]))

    cache_dict = {
        "user_id": user_id,
        "meal_type": meal_type.strip().lower(),
        "servings": int(servings),
        "target_count": TARGET_RECIPE_COUNT,
        "model_name": model_name.strip(),
        "prompt_version": prompt_version.strip(),
        "rules_version": rules_version.strip(),
        "pantry": [
            {
                "id": ing_id,
                "name": name,
                "qty": qty,
                "unit": unit,
                "expiry": expiry,
            }
            for (ing_id, name, qty, unit, expiry) in normalized_items
        ],
    }

    canonical_json = json.dumps(cache_dict, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


def _db_recipes_pass_validation(
    cached: list[Recipe],
    pantry_inputs: list[PantryItemInput],
    meal_type: MealType,
) -> bool:
    """Re-validates cached ORM Recipe records against current shared recommendation rules."""
    try:
        llm_recipes = [
            LLMRecipe(
                title=r.title,
                summary=r.summary,
                emoji=r.emoji,
                time_minutes=r.cooking_time,
                difficulty=r.difficulty,  # type: ignore[arg-type]
                servings=r.servings,
                ingredients=r.ingredients,  # type: ignore[arg-type]
                uses=r.uses,
                missing=r.missing,
                steps=r.steps,
                nutrition=r.nutrition,  # type: ignore[arg-type]
            )
            for r in cached
        ]
    except Exception as err:
        logger.warning("Cached recipe failed Pydantic conversion: %s", err)
        return False

    result = validate_and_normalize_recipes(
        recipes=llm_recipes,
        pantry_items=pantry_inputs,
        meal_type=meal_type,
    )
    if len(result.valid_recipes) != len(cached):
        logger.warning(
            "Cached recipes failed shared validation (%d/%d valid); invalidating cache entry.",
            len(result.valid_recipes),
            len(cached),
        )
        return False
    return True


def get_cached_recipes(
    db: Session,
    user_id: int,
    cache_hash: str,
    pantry_inputs: list[PantryItemInput] | None = None,
    meal_type: MealType | None = None,
) -> list[Recipe] | None:
    """Retrieves cached recipes (1 to TARGET_RECIPE_COUNT) from PostgreSQL if matching, unexpired, and valid."""
    expire_hours = get_cache_expire_hours()
    cutoff_time = utc_now_naive() - timedelta(hours=expire_hours)

    stmt = (
        select(Recipe)
        .where(
            Recipe.user_id == user_id,
            Recipe.cache_hash == cache_hash,
            Recipe.created_at >= cutoff_time,
        )
        .order_by(Recipe.id.asc())
    )
    cached = list(db.scalars(stmt).all())
    if not (1 <= len(cached) <= TARGET_RECIPE_COUNT):
        return None

    if pantry_inputs is not None and meal_type is not None:
        if not _db_recipes_pass_validation(cached, pantry_inputs, meal_type):
            return None

    return cached


def save_recipes_to_db(
    db: Session,
    user_id: int,
    recipes: list[LLMRecipe],
    cache_hash: str,
) -> list[Recipe]:
    """Persists validated LLM recipes to PostgreSQL associated with the user and cache hash."""
    # Detach any prior cached entries with the same cache_hash while preserving saved recipes for GET /recipes/{id}
    db.execute(
        update(Recipe)
        .where(
            Recipe.user_id == user_id,
            Recipe.cache_hash == cache_hash,
        )
        .values(cache_hash=None)
    )

    db_records: list[Recipe] = []
    for r in recipes:
        db_recipe = Recipe(
            user_id=user_id,
            title=r.title,
            summary=r.summary,
            emoji=r.emoji,
            cooking_time=r.time_minutes,
            difficulty=r.difficulty,
            servings=r.servings,
            ingredients=[ing.model_dump() for ing in r.ingredients],
            uses=r.uses,
            missing=r.missing,
            steps=r.steps,
            nutrition=r.nutrition.model_dump(),
            cache_hash=cache_hash,
        )
        db.add(db_recipe)
        db_records.append(db_recipe)

    db.commit()
    for rec in db_records:
        db.refresh(rec)

    return db_records
