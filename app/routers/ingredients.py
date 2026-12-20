from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.llm.validator import normalize_persian_text
from app.models import Ingredient
from app.schemas.error import error_responses
from app.schemas.ingredient import IngredientOut

router = APIRouter(prefix="/ingredients", tags=["Ingredients"])


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _run_ingredient_search(q: str, limit: int, db: Session) -> list[Ingredient]:
    raw_cleaned = " ".join(q.strip().split())
    normalized_q = normalize_persian_text(q)
    if not normalized_q and not raw_cleaned:
        return []

    conditions = []
    if normalized_q:
        conditions.append(
            Ingredient.normalized_name.ilike(
                f"%{_escape_like(normalized_q)}%",
                escape="\\",
            )
        )
    if raw_cleaned:
        conditions.append(
            Ingredient.name.ilike(
                f"%{_escape_like(raw_cleaned)}%",
                escape="\\",
            )
        )

    stmt = (
        select(Ingredient)
        .where(or_(*conditions))
        .order_by(Ingredient.name)
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


@router.get(
    "",
    response_model=list[IngredientOut],
    responses=error_responses(
        (422, "INVALID_REQUEST", "پارامترهای جستجو نامعتبر است."),
    ),
)
def autocomplete_ingredients(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Autocomplete ingredients (alias of GET /ingredients/search)."""
    return _run_ingredient_search(q, limit, db)


@router.get(
    "/search",
    response_model=list[IngredientOut],
    responses=error_responses(
        (422, "INVALID_REQUEST", "پارامترهای جستجو نامعتبر است."),
    ),
)
def search_ingredients(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    return _run_ingredient_search(q, limit, db)
