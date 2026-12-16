from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.auth import hash_password, verify_password
from app.exceptions import (
    AllergyExistsException,
    AllergyNotFoundException,
    InvalidCredentialsException,
    InvalidRequestException,
    RecipeNotFoundException,
    SavedRecipeExistsException,
    SavedRecipeNotFoundException,
    UsernameTakenException,
)
from app.llm.validator import normalize_persian_text
from app.models import (
    PantryItem,
    Recipe,
    SavedRecipe,
    User,
    UserAllergy,
    UserNotificationPreference,
)
from app.models.pantry_item import utc_now_naive


def update_user_name(db: Session, user: User, name: str) -> User:
    user.name = name
    db.commit()
    db.refresh(user)
    return user


def update_username(db: Session, user: User, new_username: str) -> User:
    normalized = new_username.strip().lower()
    if user.username and user.username.lower() == normalized:
        return user

    conflict = db.scalar(
        select(User.id).where(
            func.lower(User.username) == normalized,
            User.id != user.id,
        )
    )
    if conflict is not None:
        raise UsernameTakenException()

    user.username = normalized
    try:
        db.commit()
    except IntegrityError as err:
        db.rollback()
        raise UsernameTakenException() from err
    db.refresh(user)
    return user


def change_user_password(
    db: Session,
    user: User,
    current_password: str,
    new_password: str,
) -> None:
    if not verify_password(current_password, user.hashed_password):
        raise InvalidCredentialsException("رمز عبور فعلی اشتباه است.")

    user.hashed_password = hash_password(new_password)
    user.token_version += 1
    db.commit()


def delete_user_account(db: Session, user: User, password: str) -> None:
    if not verify_password(password, user.hashed_password):
        raise InvalidCredentialsException("رمز عبور تایید نشده است.")

    # Explicitly clear pantry_items (its legacy FK lacks DB-level ON DELETE CASCADE)
    db.execute(delete(PantryItem).where(PantryItem.user_id == user.id))
    db.delete(user)
    db.commit()


def list_user_allergies(db: Session, user_id: int) -> list[UserAllergy]:
    stmt = (
        select(UserAllergy)
        .where(UserAllergy.user_id == user_id)
        .order_by(UserAllergy.created_at.asc(), UserAllergy.id.asc())
    )
    return list(db.scalars(stmt).all())


def add_user_allergy(db: Session, user_id: int, ingredient_name: str) -> UserAllergy:
    normalized = normalize_persian_text(ingredient_name)
    if not normalized:
        raise InvalidRequestException("نام ماده حساسیت‌زا معتبر نیست.")

    allergy = UserAllergy(user_id=user_id, ingredient_name=normalized)
    db.add(allergy)
    try:
        db.commit()
    except IntegrityError as err:
        db.rollback()
        raise AllergyExistsException() from err
    db.refresh(allergy)
    return allergy


def delete_user_allergy(db: Session, user_id: int, allergy_id: int) -> None:
    allergy = db.scalar(
        select(UserAllergy).where(
            UserAllergy.id == allergy_id,
            UserAllergy.user_id == user_id,
        )
    )
    if allergy is None:
        raise AllergyNotFoundException()
    db.delete(allergy)
    db.commit()


def list_saved_recipes(db: Session, user_id: int) -> list[SavedRecipe]:
    stmt = (
        select(SavedRecipe)
        .options(joinedload(SavedRecipe.recipe))
        .where(SavedRecipe.user_id == user_id)
        .order_by(SavedRecipe.created_at.desc(), SavedRecipe.id.desc())
    )
    return list(db.scalars(stmt).all())


def save_user_recipe(db: Session, user_id: int, recipe_id: int) -> SavedRecipe:
    recipe = db.scalar(
        select(Recipe).where(
            Recipe.id == recipe_id,
            Recipe.user_id == user_id,
        )
    )
    if recipe is None:
        raise RecipeNotFoundException()

    saved = SavedRecipe(user_id=user_id, recipe_id=recipe.id)
    db.add(saved)
    try:
        db.commit()
    except IntegrityError as err:
        db.rollback()
        raise SavedRecipeExistsException() from err
    db.refresh(saved)
    saved.recipe = recipe
    return saved


def delete_saved_recipe(db: Session, user_id: int, recipe_id: int) -> None:
    saved = db.scalar(
        select(SavedRecipe).where(
            SavedRecipe.user_id == user_id,
            SavedRecipe.recipe_id == recipe_id,
        )
    )
    if saved is None:
        raise SavedRecipeNotFoundException()
    db.delete(saved)
    db.commit()


def get_notification_preferences(
    db: Session, user_id: int
) -> UserNotificationPreference:
    pref = db.get(UserNotificationPreference, user_id)
    if pref is None:
        return UserNotificationPreference(
            user_id=user_id,
            expiry_alert_enabled=True,
            days_before_expiry=3,
            updated_at=None,
        )
    return pref


def update_notification_preferences(
    db: Session,
    user_id: int,
    updates: dict,
) -> UserNotificationPreference:
    pref = db.get(UserNotificationPreference, user_id)
    if pref is None:
        pref = UserNotificationPreference(
            user_id=user_id,
            expiry_alert_enabled=updates.get("expiry_alert_enabled", True),
            days_before_expiry=updates.get("days_before_expiry", 3),
            updated_at=utc_now_naive(),
        )
        db.add(pref)
    else:
        if "expiry_alert_enabled" in updates:
            pref.expiry_alert_enabled = updates["expiry_alert_enabled"]
        if "days_before_expiry" in updates:
            pref.days_before_expiry = updates["days_before_expiry"]
        pref.updated_at = utc_now_naive()

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        pref = db.get(UserNotificationPreference, user_id)
        if pref is None:
            raise
        if "expiry_alert_enabled" in updates:
            pref.expiry_alert_enabled = updates["expiry_alert_enabled"]
        if "days_before_expiry" in updates:
            pref.days_before_expiry = updates["days_before_expiry"]
        pref.updated_at = utc_now_naive()
        db.commit()

    db.refresh(pref)
    return pref
