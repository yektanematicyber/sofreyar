
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Recipe, User
from app.services.shopping_service import create_shopping_list
from app.services.shopping_pdf import generate_shopping_pdf


router = APIRouter(
    prefix="/shopping-list",
    tags=["Shopping List"],
)


@router.get("/{recipe_id}/pdf")
def download_shopping_list(
    recipe_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # پیدا کردن دستور غذای متعلق به کاربر
    recipe = db.query(Recipe).filter(
        Recipe.id == recipe_id,
        Recipe.user_id == current_user.id,
    ).first()

    if recipe is None:
        raise HTTPException(
            status_code=404,
            detail="Recipe not found",
        )

    # محاسبه مواد کمبود
    missing_items = create_shopping_list(
        db=db,
        user_id=current_user.id,
        recipe=recipe,
    )

    try:
        pdf_content = generate_shopping_pdf(
            recipe_title=recipe.title,
            missing_items=missing_items,
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=500,
            detail="PDF font file is missing",
        )

    return Response(
        content=pdf_content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="shopping-list-{recipe.id}.pdf"'
            )
        },
    )
