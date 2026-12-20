import asyncio
import logging
import os
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.exceptions import (
    DatabaseException,
    HealthProfileMissingException,
    InvalidLLMResponseException,
    LLMProviderException,
    LLMTimeoutException,
)
from app.llm import (
    HealthProfileInput,
    LLMAuthenticationError,
    LLMInvalidRequestError,
    LLMInvalidResponse,
    LLMModelNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMService,
    LLMTimeout,
    get_llm_service,
)
from app.models import User
from app.rate_limiter import meal_plan_rate_limiter
from app.schemas.error import error_responses
from app.schemas.health import (
    BMIOut,
    HealthProfileOut,
    HealthProfileUpsert,
    MealPlanCreateRequest,
    MealPlanOut,
)
from app.services.health_service import (
    calculate_bmi,
    format_meal_plan_out,
    get_health_profile,
    get_user_meal_plan,
    list_user_meal_plans,
    save_meal_plan,
    upsert_health_profile,
)
from app.services.user_service import list_user_allergies

logger = logging.getLogger("safreyar.health")

router = APIRouter(prefix="/health", tags=["Health"])

DEFAULT_MEAL_PLAN_DEADLINE_SECONDS = 43.0


def _get_meal_plan_deadline_seconds() -> float:
    try:
        return float(
            os.getenv(
                "MEAL_PLAN_OVERALL_DEADLINE_SECONDS",
                str(DEFAULT_MEAL_PLAN_DEADLINE_SECONDS),
            )
        )
    except (ValueError, TypeError):
        return DEFAULT_MEAL_PLAN_DEADLINE_SECONDS


def _resolve_llm_service() -> LLMService:
    return get_llm_service()


@router.get(
    "/profile",
    response_model=HealthProfileOut,
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "HEALTH_PROFILE_MISSING", "اطلاعات سلامت هنوز ثبت نشده است."),
    ),
)
def read_health_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_health_profile(db, current_user.id)


@router.put(
    "/profile",
    response_model=HealthProfileOut,
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (400, "INVALID_REQUEST", "مقادیر قد، وزن یا سایر فیلدهای سلامت خارج از بازه مجاز است."),
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (422, "INVALID_REQUEST", "ساختار درخواست نامعتبر است."),
    ),
)
def put_health_profile(
    data: HealthProfileUpsert,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return upsert_health_profile(db, current_user.id, data)


@router.get(
    "/bmi",
    response_model=BMIOut,
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "HEALTH_PROFILE_MISSING", "اطلاعات قد و وزن هنوز ثبت نشده است."),
    ),
)
def read_bmi(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = get_health_profile(db, current_user.id)
    if profile.height_cm is None or profile.weight_kg is None:
        raise HealthProfileMissingException()
    return calculate_bmi(profile.height_cm, profile.weight_kg)


@router.post(
    "/meal-plan",
    response_model=MealPlanOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "HEALTH_PROFILE_MISSING", "اطلاعات سلامت کاربر هنوز ثبت نشده است."),
        (422, "INVALID_REQUEST", "پارامترهای برنامه غذایی نامعتبر است."),
        (429, "RATE_LIMIT_EXCEEDED", "سقف مجاز روزانه تولید برنامه غذایی تکمیل شده است."),
        (500, "DATABASE_ERROR", "خطای داخلی پایگاه داده."),
        (502, "INVALID_LLM_RESPONSE", "پاسخ دریافتی از هوش مصنوعی ساختار معتبری نداشت."),
        (502, "LLM_PROVIDER_ERROR", "خطا در برقراری ارتباط با ارائه‌دهنده هوش مصنوعی."),
        (504, "LLM_TIMEOUT", "پاسخ سرویس هوش مصنوعی بیش از حد مجاز طول کشید."),
    ),
)
async def create_meal_plan(
    payload: MealPlanCreateRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    llm_service: LLMService = Depends(_resolve_llm_service),
) -> MealPlanOut:
    req = payload or MealPlanCreateRequest()

    # 1. Require existing health profile before consuming rate limit
    profile = get_health_profile(db, current_user.id)

    # 2. Per-user daily rate limit (default: 3/day, configurable)
    meal_plan_rate_limiter.check(current_user.id)

    # 3. Load user's saved allergies
    allergies = [a.ingredient_name for a in list_user_allergies(db, current_user.id)]
    effective_goal = req.goal or profile.goal

    profile_input = HealthProfileInput(
        gender=profile.gender,  # type: ignore[arg-type]
        birth_year=profile.birth_year,
        height_cm=profile.height_cm,
        weight_kg=profile.weight_kg,
        activity_level=profile.activity_level,  # type: ignore[arg-type]
        goal=effective_goal,  # type: ignore[arg-type]
    )

    request_id = str(uuid.uuid4())
    deadline_seconds = _get_meal_plan_deadline_seconds()

    try:
        generated = await asyncio.wait_for(
            llm_service.generate_meal_plan(
                profile=profile_input,
                days=req.days,
                goal=effective_goal,  # type: ignore[arg-type]
                allergies=allergies,
                user_id=current_user.id,
                request_id=request_id,
            ),
            timeout=deadline_seconds,
        )
    except (LLMTimeout, asyncio.TimeoutError) as err:
        logger.warning("Meal plan generation timed out for user_id=%d", current_user.id)
        raise LLMTimeoutException() from err
    except LLMInvalidResponse as err:
        logger.error("Meal plan LLM response invalid for user_id=%d", current_user.id)
        raise InvalidLLMResponseException() from err
    except LLMInvalidRequestError as err:
        logger.error("Meal plan LLM request rejected for user_id=%d", current_user.id)
        raise LLMProviderException(
            detail="ساختار درخواست ارسالی به سرویس هوش مصنوعی معتبر نبود."
        ) from err
    except LLMModelNotFoundError as err:
        logger.error("Meal plan LLM model unavailable for user_id=%d", current_user.id)
        raise LLMProviderException(detail="مدل هوش مصنوعی انتخاب‌شده در دسترس نیست.") from err
    except LLMAuthenticationError as err:
        logger.error("Meal plan LLM auth failure for user_id=%d", current_user.id)
        raise LLMProviderException(detail="خطا در احراز هویت سرویس هوش مصنوعی.") from err
    except LLMRateLimitError as err:
        logger.warning("Meal plan LLM provider rate limit reached for user_id=%d", current_user.id)
        raise LLMProviderException(
            detail="سقف مصرف ارائه‌دهنده هوش مصنوعی به پایان رسیده است."
        ) from err
    except LLMProviderError as err:
        logger.error("Meal plan LLM provider error for user_id=%d", current_user.id)
        raise LLMProviderException() from err
    except Exception as err:
        logger.exception("Unexpected error during meal plan generation for user_id=%d", current_user.id)
        raise LLMProviderException() from err

    try:
        record = save_meal_plan(db, current_user.id, generated)
    except SQLAlchemyError as err:
        logger.exception("Database error while saving meal plan for user_id=%d", current_user.id)
        raise DatabaseException() from err

    return format_meal_plan_out(record)


@router.get(
    "/meal-plans",
    response_model=list[MealPlanOut],
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
    ),
)
def read_meal_plans(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_user_meal_plans(db, current_user.id)


@router.get(
    "/meal-plans/{plan_id}",
    response_model=MealPlanOut,
    status_code=status.HTTP_200_OK,
    responses=error_responses(
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "MEAL_PLAN_NOT_FOUND", "برنامه غذایی مورد نظر یافت نشد."),
    ),
)
def read_meal_plan_by_id(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_user_meal_plan(db, current_user.id, plan_id)
