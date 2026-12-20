import logging

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.exceptions import AppException
from app.models import User
from app.schemas.error import error_responses
from app.schemas.shopping_list import (
    DeleteCheckedResponse,
    FromRecipeRequest,
    FromRecipeResponse,
    ShoppingItemCreate,
    ShoppingItemOut,
    ShoppingItemUpdate,
)
from app.services.shopping_pdf import generate_shopping_pdf
from app.services.shopping_service import (
    add_missing_from_recipe,
    create_shopping_item,
    delete_checked_items,
    delete_shopping_item,
    list_shopping_items,
    update_shopping_item,
)

logger = logging.getLogger("safreyar.shopping")

router = APIRouter(
    prefix="/shopping-list",
    tags=["Shopping List"],
)


@router.get(
    "",
    response_model=list[ShoppingItemOut],
    status_code=status.HTTP_200_OK,
    responses=error_responses((401, "UNAUTHORIZED", "احراز هویت نامعتبر است.")),
)
def get_shopping_list(
    include_checked: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lists the current user's shopping items (unchecked first, then checked, then created_at)."""
    return list_shopping_items(db, current_user.id, include_checked=include_checked)


@router.post(
    "",
    response_model=ShoppingItemOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (409, "SHOPPING_ITEM_EXISTS", "این مورد از قبل در لیست خرید وجود دارد."),
        (422, "INVALID_REQUEST", "داده‌های ورودی نامعتبر است."),
    ),
)
def add_shopping_item(
    data: ShoppingItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Adds a new item to the current user's shopping list."""
    return create_shopping_item(db, current_user.id, data)


@router.post(
    "/from-recipe",
    response_model=FromRecipeResponse,
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "RECIPE_NOT_FOUND", "دستور پخت مورد نظر یافت نشد."),
        (409, "SHOPPING_ITEM_EXISTS", "تداخل همزمانی در افزودن به لیست خرید."),
    ),
)
def add_from_recipe(
    data: FromRecipeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Adds missing ingredients from a saved recipe owned by the current user."""
    added, skipped = add_missing_from_recipe(db, current_user.id, data.recipe_id)
    return FromRecipeResponse(added=added, skipped=skipped)


@router.get(
    "/pdf",
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (500, "PDF_GENERATION_FAILED", "تولید فایل PDF لیست خرید با خطا مواجه شد."),
    ),
)
def download_shopping_list_pdf(
    include_checked: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Downloads the current user's shopping list (matching GET /shopping-list) as a Persian RTL PDF."""
    items = list_shopping_items(db, current_user.id, include_checked=include_checked)
    try:
        pdf_content = generate_shopping_pdf(items)
    except FileNotFoundError as err:
        logger.exception("PDF font file is missing")
        raise AppException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="فایل فونت PDF یافت نشد.",
            error_code="PDF_FONT_MISSING",
        ) from err
    except Exception as err:
        logger.exception("Failed to generate shopping list PDF: %s", err)
        raise AppException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="تولید فایل PDF لیست خرید با خطا مواجه شد.",
            error_code="PDF_GENERATION_FAILED",
        ) from err

    return Response(
        content=pdf_content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="shopping-list.pdf"',
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )


@router.delete(
    "/checked",
    response_model=DeleteCheckedResponse,
    status_code=status.HTTP_200_OK,
    responses=error_responses((401, "UNAUTHORIZED", "احراز هویت نامعتبر است.")),
)
def clear_checked_items(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Deletes all checked items from the current user's shopping list."""
    deleted = delete_checked_items(db, current_user.id)
    return DeleteCheckedResponse(deleted=deleted)


@router.patch(
    "/{item_id}",
    response_model=ShoppingItemOut,
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "SHOPPING_ITEM_NOT_FOUND", "آیتم مورد نظر در لیست خرید یافت نشد."),
        (409, "SHOPPING_ITEM_EXISTS", "این مورد از قبل در لیست خرید وجود دارد."),
        (422, "INVALID_REQUEST", "داده‌های ورودی نامعتبر است."),
    ),
)
def patch_shopping_item(
    item_id: int,
    data: ShoppingItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Updates an existing shopping list item owned by the current user."""
    return update_shopping_item(db, current_user.id, item_id, data)


@router.delete(
    "/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "SHOPPING_ITEM_NOT_FOUND", "آیتم مورد نظر در لیست خرید یافت نشد."),
    ),
)
def remove_shopping_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Deletes a single shopping list item owned by the current user."""
    delete_shopping_item(db, current_user.id, item_id)
