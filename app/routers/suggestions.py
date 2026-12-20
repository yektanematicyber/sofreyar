import asyncio
from contextlib import asynccontextmanager
from datetime import date
import logging
import os
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_user
from app.exceptions import (
    DatabaseException,
    EmptyPantryException,
    InvalidLLMResponseException,
    LLMProviderException,
    LLMTimeoutException,
    PantryItemNotFoundException,
)
from app.llm import (
    LLMAuthenticationError,
    LLMInvalidRequestError,
    LLMInvalidResponse,
    LLMModelNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMService,
    LLMTimeout,
    PantryItemInput,
    TARGET_RECIPE_COUNT,
    get_llm_service,
    validate_and_normalize_recipes,
)
from app.llm.telemetry import log_llm_telemetry
from app.models import PantryItem, User
from app.rate_limiter import suggestions_rate_limiter
from app.schemas.error import error_responses
from app.schemas.recipe import RecipeOut, SuggestionRequest
from app.services.recipe_cache import (
    compute_recipe_cache_hash,
    get_cached_recipes,
    save_recipes_to_db,
)

logger = logging.getLogger("safreyar.suggestions")

router = APIRouter(prefix="/suggestions", tags=["Meal Suggestions"])

DEFAULT_SUGGESTIONS_DEADLINE_SECONDS = 43.0

# Per-(user_id, cache_hash) in-flight locks for double-tap deduplication (S2-17)
_inflight_locks: dict[tuple[int, str], asyncio.Lock] = {}
_inflight_refcounts: dict[tuple[int, str], int] = {}


def get_suggestions_deadline_seconds() -> float:
    try:
        return float(
            os.getenv(
                "SUGGESTIONS_OVERALL_DEADLINE_SECONDS",
                str(DEFAULT_SUGGESTIONS_DEADLINE_SECONDS),
            )
        )
    except (ValueError, TypeError):
        return DEFAULT_SUGGESTIONS_DEADLINE_SECONDS


@asynccontextmanager
async def _acquire_suggestion_lock(user_id: int, cache_hash: str):
    key = (user_id, cache_hash)
    lock = _inflight_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _inflight_locks[key] = lock
    _inflight_refcounts[key] = _inflight_refcounts.get(key, 0) + 1
    try:
        async with lock:
            yield
    finally:
        remaining = _inflight_refcounts.get(key, 1) - 1
        if remaining <= 0:
            _inflight_refcounts.pop(key, None)
            _inflight_locks.pop(key, None)
        else:
            _inflight_refcounts[key] = remaining


def _resolve_llm_service() -> LLMService:
    return get_llm_service()


@router.post(
    "",
    response_model=list[RecipeOut],
    status_code=status.HTTP_200_OK,
    summary="Suggest 4 recipes based on current pantry items",
    responses=error_responses(
        (400, "EMPTY_PANTRY", "انبار خالی است یا تمام مواد آن منقضی شده‌اند."),
        (401, "UNAUTHORIZED", "احراز هویت نامعتبر است."),
        (404, "PANTRY_ITEM_NOT_FOUND", "شناسه ماده غذایی انتخاب‌شده در انبار کاربر یافت نشد."),
        (422, "INVALID_REQUEST", "پارامترهای درخواست نامعتبر است."),
        (429, "RATE_LIMIT_EXCEEDED", "سقف مجاز درخواست‌های پیشنهاد غذا در ساعت پر شده است."),
        (500, "DATABASE_ERROR", "خطای داخلی پایگاه داده."),
        (502, "INVALID_LLM_RESPONSE", "پاسخ دریافتی از هوش مصنوعی ساختار معتبری نداشت."),
        (502, "LLM_PROVIDER_ERROR", "خطا در برقراری ارتباط با ارائه‌دهنده هوش مصنوعی."),
        (504, "LLM_TIMEOUT", "پاسخ سرویس هوش مصنوعی بیش از حد مجاز طول کشید."),
    ),
)
async def generate_suggestions(
    payload: SuggestionRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    llm_service: LLMService = Depends(_resolve_llm_service),
) -> list[RecipeOut]:
    """Generates 4 personalized Persian recipes based on user pantry items.

    Features:
      - Authenticated user isolation and optional `pantry_item_ids` selection
      - Source of truth: user's PostgreSQL pantry items
      - Empty pantry and expired-item food safety check (400 EMPTY_PANTRY)
      - Expiration prioritization & prompt-injection protection
      - Deterministic SHA-256 caching (24h, cache hits do not consume rate limit)
      - Per-(user, cache_hash) double-tap lock with double-checked cache read
      - Overall 43-second deadline mapped to 504 LLM_TIMEOUT
      - Hourly per-user rate limit (default 10 real LLM calls/hour)
    """
    req = payload or SuggestionRequest()

    # 1. Retrieve pantry items belonging strictly to the authenticated user
    requested_ids: list[int] | None = None
    if req.pantry_item_ids is not None:
        if len(req.pantry_item_ids) == 0:
            raise EmptyPantryException()
        requested_ids = list(dict.fromkeys(req.pantry_item_ids))

    try:
        stmt = (
            select(PantryItem)
            .options(joinedload(PantryItem.ingredient))
            .where(PantryItem.user_id == current_user.id)
        )
        if requested_ids is not None:
            stmt = stmt.where(PantryItem.id.in_(requested_ids))
        pantry_records = list(db.scalars(stmt).all())
    except SQLAlchemyError as err:
        logger.exception(
            "Database error while fetching pantry items for user_id=%d: %s",
            current_user.id,
            err,
        )
        raise DatabaseException() from err

    if requested_ids is not None and len(pantry_records) != len(requested_ids):
        raise PantryItemNotFoundException()

    # 2. Handle empty pantry and enforce deterministic backend food safety
    if not pantry_records:
        raise EmptyPantryException()

    today = date.today()
    safe_pantry_records = [
        item for item in pantry_records
        if item.expiry_date is None or item.expiry_date >= today
    ]

    if not safe_pantry_records:
        logger.warning(
            "All pantry items for user_id=%d are expired; rejecting for food safety",
            current_user.id,
        )
        raise EmptyPantryException(
            detail="تمام مواد غذایی موجود در انبار شما منقضی شده‌اند. لطفاً مواد تازه به انبار خود اضافه کنید."
        )

    # 3. Transform verified safe DB records to LLM input contracts
    pantry_inputs = [
        PantryItemInput(
            name=item.ingredient.name,
            quantity=item.quantity,
            unit=item.unit,
            expiry_date=item.expiry_date,
        )
        for item in safe_pantry_records
        if item.ingredient
    ]

    # 4. Compute deterministic cache hash based on safe pantry inventory
    cleaned_excludes = [t.strip() for t in req.exclude_titles if t and t.strip()]
    bypass_cache = bool(req.refresh or cleaned_excludes)

    cache_hash = compute_recipe_cache_hash(
        user_id=current_user.id,
        meal_type=req.meal_type,
        servings=req.servings,
        pantry_items=safe_pantry_records,
    )

    # 5. Fast-path cache lookup BEFORE rate limiting (S2-16: cache hits never consume quota)
    if not bypass_cache:
        try:
            cached_recipes = get_cached_recipes(
                db=db,
                user_id=current_user.id,
                cache_hash=cache_hash,
                pantry_inputs=pantry_inputs,
                meal_type=req.meal_type,
            )
        except SQLAlchemyError as err:
            logger.exception(
                "Database error while checking recipe cache for user_id=%d: %s",
                current_user.id,
                err,
            )
            raise DatabaseException() from err

        if cached_recipes:
            logger.info(
                "Recipe cache hit | user_id=%d cache_hash=%s",
                current_user.id,
                cache_hash[:8],
            )
            log_llm_telemetry(
                user_id=current_user.id,
                request_id=str(uuid.uuid4()),
                model_name="cache",
                input_tokens=0,
                output_tokens=0,
                latency_ms=1.0,
                status="success",
                from_cache=True,
            )
            return cached_recipes

    # 6. Double-tap protection: per-(user_id, cache_hash) lock with second cache check inside (S2-17)
    async with _acquire_suggestion_lock(current_user.id, cache_hash):
        if not bypass_cache:
            try:
                db.expire_all()
                cached_recipes = get_cached_recipes(
                    db=db,
                    user_id=current_user.id,
                    cache_hash=cache_hash,
                    pantry_inputs=pantry_inputs,
                    meal_type=req.meal_type,
                )
            except SQLAlchemyError as err:
                logger.exception(
                    "Database error during locked cache re-check for user_id=%d: %s",
                    current_user.id,
                    err,
                )
                raise DatabaseException() from err

            if cached_recipes:
                logger.info(
                    "Recipe cache hit (post-lock) | user_id=%d cache_hash=%s",
                    current_user.id,
                    cache_hash[:8],
                )
                log_llm_telemetry(
                    user_id=current_user.id,
                    request_id=str(uuid.uuid4()),
                    model_name="cache",
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=1.0,
                    status="success",
                    from_cache=True,
                )
                return cached_recipes

        # 7. Enforce per-user hourly rate limit ONLY right before a real LLM call (S2-16, S2-20)
        suggestions_rate_limiter.check(current_user.id)

        # 8. Call LLM service under overall 43-second deadline (S2-18)
        request_id = str(uuid.uuid4())
        model_name = getattr(
            getattr(llm_service, "config", None), "gemini_model", "fake-persian-model"
        )
        deadline_seconds = get_suggestions_deadline_seconds()

        try:
            llm_kwargs = {"exclude_titles": cleaned_excludes} if cleaned_excludes else {}
            generated_recipes = await asyncio.wait_for(
                llm_service.generate_recipes(
                    pantry_items=pantry_inputs,
                    meal_type=req.meal_type,
                    servings=req.servings,
                    user_id=current_user.id,
                    request_id=request_id,
                    **llm_kwargs,
                ),
                timeout=deadline_seconds,
            )
        except (LLMTimeout, asyncio.TimeoutError) as err:
            logger.warning("LLM call timed out for user_id=%d: %s", current_user.id, err)
            raise LLMTimeoutException() from err
        except LLMInvalidResponse as err:
            logger.error("LLM generated invalid response for user_id=%d: %s", current_user.id, err)
            raise InvalidLLMResponseException() from err
        except LLMInvalidRequestError as err:
            logger.error("LLM rejected request format for user_id=%d: %s", current_user.id, err)
            raise LLMProviderException(
                detail="ساختار درخواست ارسالی به سرویس هوش مصنوعی معتبر نبود."
            ) from err
        except LLMModelNotFoundError as err:
            logger.error("Configured LLM model unavailable for user_id=%d: %s", current_user.id, err)
            raise LLMProviderException(detail="مدل هوش مصنوعی انتخاب‌شده در دسترس نیست.") from err
        except LLMAuthenticationError as err:
            logger.error("LLM authentication failure for user_id=%d: %s", current_user.id, err)
            raise LLMProviderException(detail="خطا در احراز هویت سرویس هوش مصنوعی.") from err
        except LLMRateLimitError as err:
            logger.warning("LLM provider rate limit exceeded for user_id=%d: %s", current_user.id, err)
            raise LLMProviderException(detail="سقف مصرف ارائه‌دهنده هوش مصنوعی به پایان رسیده است.") from err
        except LLMProviderError as err:
            logger.error("LLM provider error for user_id=%d: %s", current_user.id, err)
            raise LLMProviderException() from err
        except Exception as err:
            logger.exception("Unexpected LLM provider error for user_id=%d: %s", current_user.id, err)
            log_llm_telemetry(
                user_id=current_user.id,
                request_id=request_id,
                model_name=model_name,
                input_tokens=0,
                output_tokens=0,
                latency_ms=0.0,
                status="provider_error",
            )
            raise LLMProviderException() from err

        # 9. Independent backend validation gate before DB persistence
        final_validation = validate_and_normalize_recipes(
            recipes=generated_recipes,
            pantry_items=pantry_inputs,
            meal_type=req.meal_type,
        )
        if not final_validation.valid_recipes:
            logger.error(
                "All LLM recipes failed final backend validation for user_id=%d: %s",
                current_user.id,
                final_validation.rejection_reasons,
            )
            raise InvalidLLMResponseException()

        # 10. Persist validated recipes (up to 4) in PostgreSQL with cache hash
        try:
            saved_recipes = save_recipes_to_db(
                db=db,
                user_id=current_user.id,
                recipes=final_validation.valid_recipes[:TARGET_RECIPE_COUNT],
                cache_hash=cache_hash,
            )
        except SQLAlchemyError as err:
            logger.exception(
                "Database error while saving recipes for user_id=%d: %s",
                current_user.id,
                err,
            )
            raise DatabaseException() from err

        return saved_recipes
