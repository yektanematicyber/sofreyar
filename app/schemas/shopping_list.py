from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ShoppingUnit = Literal["g", "kg", "ml", "l", "piece"]


def _validate_non_empty_name(value: str) -> str:
    trimmed = " ".join(value.strip().split())
    if not trimmed:
        raise ValueError("نام ماده غذایی نمی‌تواند خالی باشد.")
    if len(trimmed) > 100:
        raise ValueError("نام ماده غذایی نباید بیشتر از ۱۰۰ کاراکتر باشد.")
    return trimmed


class ShoppingItemCreate(BaseModel):
    name: str = Field(..., description="نام ماده غذایی (۱ تا ۱۰۰ کاراکتر)")
    quantity: float | None = Field(
        default=None,
        gt=0,
        le=1_000_000,
        allow_inf_nan=False,
        description="مقدار (بزرگتر از صفر)",
    )
    unit: ShoppingUnit | None = Field(default=None, description="واحد: g, kg, ml, l, piece")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _validate_non_empty_name(value)

    @model_validator(mode="after")
    def validate_quantity_unit_pair(self) -> "ShoppingItemCreate":
        if (self.quantity is None) != (self.unit is None):
            raise ValueError("مقدار و واحد باید با هم وارد شوند یا هر دو خالی باشند.")
        return self


class ShoppingItemUpdate(BaseModel):
    name: str | None = Field(default=None, description="نام جدید ماده غذایی")
    quantity: float | None = Field(
        default=None,
        gt=0,
        le=1_000_000,
        allow_inf_nan=False,
        description="مقدار جدید",
    )
    unit: ShoppingUnit | None = Field(default=None, description="واحد جدید")
    is_checked: bool | None = Field(default=None, description="وضعیت خریداری‌شدن")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_non_empty_name(value)

    @model_validator(mode="after")
    def validate_non_null_required_fields(self) -> "ShoppingItemUpdate":
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("نام ماده غذایی نمی‌تواند خالی (null) باشد.")
        if "is_checked" in self.model_fields_set and self.is_checked is None:
            raise ValueError("وضعیت خرید نمی‌تواند خالی (null) باشد.")
        return self


class ShoppingItemOut(BaseModel):
    id: int
    name: str
    quantity: float | None
    unit: str | None
    is_checked: bool
    source_recipe_id: int | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FromRecipeRequest(BaseModel):
    recipe_id: int = Field(..., gt=0, description="شناسه دستور پخت ذخیره‌شده")


class FromRecipeResponse(BaseModel):
    added: list[ShoppingItemOut]
    skipped: list[str]


class DeleteCheckedResponse(BaseModel):
    deleted: int
