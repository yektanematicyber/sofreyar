from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import User
from app.schemas.auth import MessageResponse
from app.schemas.user import (
    AccountDeleteRequest,
    AllergyCreate,
    AllergyOut,
    NotificationPreferencesOut,
    NotificationPreferencesUpdate,
    PasswordChangeRequest,
    SavedRecipeCreate,
    SavedRecipeOut,
    UserNameUpdate,
    UsernameUpdate,
    UserProfileOut,
)
from app.services.user_service import (
    add_user_allergy,
    change_user_password,
    delete_saved_recipe,
    delete_user_account,
    delete_user_allergy,
    get_notification_preferences,
    list_saved_recipes,
    list_user_allergies,
    save_user_recipe,
    update_notification_preferences,
    update_user_name,
    update_username,
)

router = APIRouter(prefix="/users", tags=["Users & Profile"])


@router.get("/me", response_model=UserProfileOut, status_code=status.HTTP_200_OK)
def get_my_profile(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserProfileOut, status_code=status.HTTP_200_OK)
def patch_my_name(
    data: UserNameUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return update_user_name(db, current_user, data.name)


@router.patch("/me/username", response_model=UserProfileOut, status_code=status.HTTP_200_OK)
def patch_my_username(
    data: UsernameUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return update_username(db, current_user, data.username)


@router.post("/me/password", response_model=MessageResponse, status_code=status.HTTP_200_OK)
def change_my_password(
    data: PasswordChangeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    change_user_password(db, current_user, data.current_password, data.new_password)
    return {"message": "رمز عبور با موفقیت تغییر یافت."}


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(
    data: AccountDeleteRequest = Body(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    delete_user_account(db, current_user, data.password)


@router.get("/me/allergies", response_model=list[AllergyOut], status_code=status.HTTP_200_OK)
def get_my_allergies(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_user_allergies(db, current_user.id)


@router.post("/me/allergies", response_model=AllergyOut, status_code=status.HTTP_201_CREATED)
def create_my_allergy(
    data: AllergyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return add_user_allergy(db, current_user.id, data.ingredient_name)


@router.delete("/me/allergies/{allergy_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_allergy(
    allergy_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    delete_user_allergy(db, current_user.id, allergy_id)


@router.get("/me/saved-recipes", response_model=list[SavedRecipeOut], status_code=status.HTTP_200_OK)
def get_my_saved_recipes(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_saved_recipes(db, current_user.id)


@router.post("/me/saved-recipes", response_model=SavedRecipeOut, status_code=status.HTTP_201_CREATED)
def create_my_saved_recipe(
    data: SavedRecipeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return save_user_recipe(db, current_user.id, data.recipe_id)


@router.delete("/me/saved-recipes/{recipe_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_saved_recipe(
    recipe_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    delete_saved_recipe(db, current_user.id, recipe_id)


@router.get(
    "/me/notification-preferences",
    response_model=NotificationPreferencesOut,
    status_code=status.HTTP_200_OK,
)
def get_my_notification_preferences(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_notification_preferences(db, current_user.id)


@router.patch(
    "/me/notification-preferences",
    response_model=NotificationPreferencesOut,
    status_code=status.HTTP_200_OK,
)
def patch_my_notification_preferences(
    data: NotificationPreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return update_notification_preferences(
        db, current_user.id, data.model_dump(exclude_unset=True)
    )
