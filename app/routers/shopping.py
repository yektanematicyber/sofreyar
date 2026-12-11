
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.exceptions import DatabaseException
from app.models import Recipe, User
from app.services.recipe_pdf import generate_recipe_pdf


logger = logging.getLogger("safreyar.shopping")

router = APIRouter(
    prefix="/shopping-list",
    tags=["Shopping List"],
)


@router.get("/{recipe_id}/pdf")
def download_recipe_pdf(
    recipe_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Download the complete saved recipe as a PDF."""

    try:
        recipe = db.query(Recipe).filter(
            Recipe.id == recipe_id,
            Recipe.user_id == current_user.id,
        ).first()

    except SQLAlchemyError as err:
        logger.exception(
            "Database error while fetching recipe_id=%d: %s",
            recipe_id,
            err,
        )
        raise DatabaseException() from err

    if recipe is None:
        raise HTTPException(
            status_code=404,
            detail="Recipe not found",
        )

    try:
        pdf_content = generate_recipe_pdf(recipe)

    except FileNotFoundError:
        logger.exception("PDF font file is missing")
        raise HTTPException(
            status_code=500,
            detail="PDF font file is missing",
        )

    except Exception as err:
        logger.exception(
            "Failed to generate PDF for recipe_id=%d: %s",
            recipe_id,
            err,
        )
        raise HTTPException(
            status_code=500,
            detail="Could not generate recipe PDF",
        )

    return Response(
        content=pdf_content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="recipe-{recipe.id}.pdf"'
            )
        },
    )
