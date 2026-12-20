from typing import Any
from fastapi import HTTPException, status


class AppException(HTTPException):
    """Base application exception supporting a standardized machine-readable error code."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        error_code: str,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.error_code = error_code
        self.extra = extra or {}


class EmptyPantryException(AppException):
    def __init__(self, detail: str = "انبار شما خالی است. لطفاً ابتدا موادی به انبار خود اضافه کنید."):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
            error_code="EMPTY_PANTRY",
        )


class InvalidRequestException(AppException):
    def __init__(self, detail: str = "درخواست نامعتبر است.", extra: dict[str, Any] | None = None):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=detail,
            error_code="INVALID_REQUEST",
            extra=extra,
        )


class BadRequestException(AppException):
    def __init__(self, detail: str = "داده‌های ورودی نامعتبر است.", error_code: str = "INVALID_REQUEST"):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
            error_code=error_code,
        )


class LLMTimeoutException(AppException):
    def __init__(self, detail: str = "پاسخ سرویس هوش مصنوعی بیش از حد مجاز طول کشید. لطفاً مجدداً تلاش کنید."):
        super().__init__(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=detail,
            error_code="LLM_TIMEOUT",
        )


class LLMProviderException(AppException):
    def __init__(self, detail: str = "خطا در برقراری ارتباط با ارائه‌دهنده هوش مصنوعی."):
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
            error_code="LLM_PROVIDER_ERROR",
        )


class InvalidLLMResponseException(AppException):
    def __init__(self, detail: str = "پاسخ دریافتی از هوش مصنوعی ساختار معتبری نداشت."):
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
            error_code="INVALID_LLM_RESPONSE",
        )


class RateLimitExceededException(AppException):
    def __init__(self, retry_after: int, detail: str | None = None):
        message = detail or f"سقف مجاز درخواست‌های پیشنهاد غذا به پایان رسیده است. لطفاً {retry_after} ثانیه دیگر امتحان کنید."
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=message,
            error_code="RATE_LIMIT_EXCEEDED",
            headers={"Retry-After": str(retry_after)},
        )


class RecipeNotFoundException(AppException):
    def __init__(self, detail: str = "دستور پخت مورد نظر یافت نشد."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="RECIPE_NOT_FOUND",
        )


class ShoppingItemExistsException(AppException):
    def __init__(self, detail: str = "این مورد از قبل در لیست خرید شما وجود دارد."):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            error_code="SHOPPING_ITEM_EXISTS",
        )


class ShoppingItemNotFoundException(AppException):
    def __init__(self, detail: str = "آیتم مورد نظر در لیست خرید یافت نشد."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="SHOPPING_ITEM_NOT_FOUND",
        )


class NotificationNotFoundException(AppException):
    def __init__(self, detail: str = "اعلان مورد نظر یافت نشد."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="NOTIFICATION_NOT_FOUND",
        )


class InvalidResetTokenException(AppException):
    def __init__(self, detail: str = "توکن بازیابی نامعتبر یا منقضی شده است."):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
            error_code="INVALID_RESET_TOKEN",
        )


class InvalidCredentialsException(AppException):
    def __init__(self, detail: str = "اطلاعات احراز هویت نامعتبر است."):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detail,
            error_code="INVALID_CREDENTIALS",
        )


class UsernameTakenException(AppException):
    def __init__(self, detail: str = "این نام کاربری قبلاً انتخاب شده است."):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            error_code="USERNAME_TAKEN",
        )


class AllergyExistsException(AppException):
    def __init__(self, detail: str = "این حساسیت غذایی قبلاً ثبت شده است."):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            error_code="ALLERGY_EXISTS",
        )


class AllergyNotFoundException(AppException):
    def __init__(self, detail: str = "حساسیت غذایی مورد نظر یافت نشد."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="ALLERGY_NOT_FOUND",
        )


class SavedRecipeExistsException(AppException):
    def __init__(self, detail: str = "این دستور پخت قبلاً ذخیره شده است."):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            error_code="SAVED_RECIPE_EXISTS",
        )


class SavedRecipeNotFoundException(AppException):
    def __init__(self, detail: str = "دستور پخت ذخیره‌شده مورد نظر یافت نشد."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="SAVED_RECIPE_NOT_FOUND",
        )


class EmailTakenException(AppException):
    def __init__(self, detail: str = "این ایمیل قبلاً ثبت شده است."):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
            error_code="EMAIL_TAKEN",
        )


class UnauthorizedCredentialsException(AppException):
    def __init__(self, detail: str = "ایمیل یا رمز عبور اشتباه است."):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            error_code="INVALID_CREDENTIALS",
            headers={"WWW-Authenticate": "Bearer"},
        )


class IngredientNotFoundException(AppException):
    def __init__(self, detail: str = "ماده غذایی مورد نظر یافت نشد."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="INGREDIENT_NOT_FOUND",
        )


class PantryItemNotFoundException(AppException):
    def __init__(self, detail: str = "آیتم مورد نظر در انبار یافت نشد."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="PANTRY_ITEM_NOT_FOUND",
        )


class HealthProfileMissingException(AppException):
    def __init__(self, detail: str = "اطلاعات سلامت شما هنوز ثبت نشده است."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="HEALTH_PROFILE_MISSING",
        )


class MealPlanNotFoundException(AppException):
    def __init__(self, detail: str = "برنامه غذایی مورد نظر یافت نشد."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
            error_code="MEAL_PLAN_NOT_FOUND",
        )


class DatabaseException(AppException):
    def __init__(self, detail: str = "خطای داخلی در پایگاه داده رخ داده است."):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=detail,
            error_code="DATABASE_ERROR",
        )
