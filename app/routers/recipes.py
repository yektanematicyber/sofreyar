import logging

from fastapi import APIRouter, Depends, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.exceptions import AppException, DatabaseException, RecipeNotFoundException
from app.models import Recipe, User
from app.schemas.error import error_responses
from app.schemas.recipe import RecipeOut
from app.services.recipe_pdf import generate_recipe_pdf

logger = logging.getLogger("safreyar.recipes")

router = APIRouter(prefix="/recipes", tags=["Recipes"])


@router.get(
    "/{recipe_id}",
    response_model=RecipeOut,
    status_code=status.HTTP_200_OK,
    summary="Get saved recipe details by ID",
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "RECIPE_NOT_FOUND", "دستور پخت مورد نظر یافت نشد."),
        (500, "DATABASE_ERROR", "خطای داخلی پایگاه داده."),
    ),
)
def get_recipe_by_id(
    recipe_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> RecipeOut:
    """Retrieves full details of a saved recipe.

    Security:
      - Authenticated user only
      - Strict ownership check: Returns 404 RECIPE_NOT_FOUND if the recipe
        does not exist or belongs to another user.
      - Zero LLM calls on retrieval.
    """
    try:
        recipe = db.scalar(
            select(Recipe).where(
                Recipe.id == recipe_id,
                Recipe.user_id == current_user.id,
            )
        )
    except SQLAlchemyError as err:
        logger.exception("Database error while fetching recipe_id=%d: %s", recipe_id, err)
        raise DatabaseException() from err

    if recipe is None:
        raise RecipeNotFoundException()

    return recipe


@router.get(
    "/{recipe_id}/pdf",
    status_code=status.HTTP_200_OK,
    summary="Download saved recipe as PDF",
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "RECIPE_NOT_FOUND", "دستور پخت مورد نظر یافت نشد."),
        (500, "PDF_GENERATION_FAILED", "تولید فایل PDF دستور پخت با خطا مواجه شد."),
    ),
)
def download_recipe_pdf(
    recipe_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Downloads the complete saved recipe as a Persian RTL PDF."""
    try:
        recipe = db.scalar(
            select(Recipe).where(
                Recipe.id == recipe_id,
                Recipe.user_id == current_user.id,
            )
        )
    except SQLAlchemyError as err:
        logger.exception("Database error while fetching recipe_id=%d: %s", recipe_id, err)
        raise DatabaseException() from err

    if recipe is None:
        raise RecipeNotFoundException()

    try:
        pdf_content = generate_recipe_pdf(recipe)
    except FileNotFoundError as err:
        logger.exception("PDF font file is missing")
        raise AppException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="فایل فونت PDF یافت نشد.",
            error_code="PDF_FONT_MISSING",
        ) from err
    except Exception as err:
        logger.exception("Failed to generate PDF for recipe_id=%d: %s", recipe_id, err)
        raise AppException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="تولید فایل PDF دستور پخت با خطا مواجه شد.",
            error_code="PDF_GENERATION_FAILED",
        ) from err

    return Response(
        content=pdf_content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="recipe-{recipe.id}.pdf"'
        },
    )
