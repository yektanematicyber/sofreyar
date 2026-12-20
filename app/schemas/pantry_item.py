from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.ingredient import IngredientOut

CANONICAL_PANTRY_UNITS = frozenset({"g", "kg", "ml", "l", "piece"})
# Backward-compatible Persian display units already used by existing Android clients
LEGACY_PERSIAN_PANTRY_UNITS = frozenset(
    {"گرم", "کیلوگرم", "میلی‌لیتر", "میلی لیتر", "لیتر", "عدد", "بسته"}
)
ALLOWED_PANTRY_UNITS = CANONICAL_PANTRY_UNITS | LEGACY_PERSIAN_PANTRY_UNITS


def validate_pantry_unit(value: str) -> str:
    cleaned = " ".join(value.strip().split())
    if cleaned.isascii():
        cleaned = cleaned.lower()
    if cleaned not in ALLOWED_PANTRY_UNITS:
        raise ValueError("واحد مجاز یکی از g, kg, ml, l, piece است.")
    return cleaned


class PantryItemCreate(BaseModel):
    ingredient_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    quantity: float = Field(gt=0, le=1_000_000, allow_inf_nan=False)
    unit: str
    expiry_date: date | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("نام ماده غذایی نمی‌تواند خالی باشد.")
        return cleaned

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str) -> str:
        return validate_pantry_unit(value)

    @model_validator(mode="after")
    def validate_ingredient_reference(self) -> "PantryItemCreate":
        has_id = self.ingredient_id is not None
        has_name = self.name is not None
        if has_id == has_name:
            raise ValueError("باید دقیقاً یکی از فیلدهای ingredient_id یا name وارد شود.")
        return self


class PantryItemUpdate(BaseModel):
    quantity: float | None = Field(default=None, gt=0, le=1_000_000, allow_inf_nan=False)
    unit: str | None = None
    expiry_date: date | None = None

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_pantry_unit(value)

    @model_validator(mode="after")
    def validate_non_null_required_fields(self) -> "PantryItemUpdate":
        if "quantity" in self.model_fields_set and self.quantity is None:
            raise ValueError("مقدار نمی‌تواند خالی باشد.")
        if "unit" in self.model_fields_set and self.unit is None:
            raise ValueError("واحد نمی‌تواند خالی باشد.")
        return self


class PantryItemOut(BaseModel):
    id: int
    ingredient_id: int
    quantity: float
    unit: str
    expiry_date: date | None
    created_at: datetime
    ingredient: IngredientOut

    model_config = ConfigDict(from_attributes=True)