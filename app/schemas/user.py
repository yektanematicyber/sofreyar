from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.schemas.auth import validate_username_value
from app.schemas.recipe import RecipeOut


class UserProfileOut(BaseModel):
    id: int
    name: str
    username: str | None = None
    email: EmailStr
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserNameUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)

    model_config = ConfigDict(extra="forbid")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("نام نمی‌تواند خالی باشد.")
        return cleaned


class UsernameUpdate(BaseModel):
    username: str = Field(min_length=3, max_length=20)

    model_config = ConfigDict(extra="forbid")

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        return validate_username_value(value)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


class AccountDeleteRequest(BaseModel):
    password: str = Field(min_length=1, max_length=72)


class AllergyCreate(BaseModel):
    ingredient_name: str = Field(min_length=1, max_length=100)

    @field_validator("ingredient_name")
    @classmethod
    def validate_ingredient_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("نام ماده حساسیت‌زا نمی‌تواند خالی باشد.")
        return cleaned


class AllergyOut(BaseModel):
    id: int
    user_id: int
    ingredient_name: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SavedRecipeCreate(BaseModel):
    recipe_id: int = Field(gt=0)


class SavedRecipeOut(BaseModel):
    id: int
    recipe_id: int
    created_at: datetime
    recipe: RecipeOut

    model_config = ConfigDict(from_attributes=True)


class NotificationPreferencesOut(BaseModel):
    expiry_alert_enabled: bool
    days_before_expiry: int
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class NotificationPreferencesUpdate(BaseModel):
    expiry_alert_enabled: bool | None = None
    days_before_expiry: int | None = Field(default=None, ge=1, le=7)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_non_null_explicit_fields(self) -> "NotificationPreferencesUpdate":
        if "expiry_alert_enabled" in self.model_fields_set and self.expiry_alert_enabled is None:
            raise ValueError("وضعیت فعال بودن اعلان نمی‌تواند خالی باشد.")
        if "days_before_expiry" in self.model_fields_set and self.days_before_expiry is None:
            raise ValueError("تعداد روز قبل از انقضا نمی‌تواند خالی باشد.")
        return self
