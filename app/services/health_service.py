from datetime import date
import math

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.exceptions import (
    BadRequestException,
    HealthProfileMissingException,
    MealPlanNotFoundException,
)
from app.llm.interface import MealPlanOutput
from app.models import MealPlan, UserHealthProfile
from app.models.pantry_item import utc_now_naive
from app.schemas.health import (
    BMIOut,
    HEALTH_MEAL_PLAN_DISCLAIMER,
    HealthProfileUpsert,
    HealthyWeightRangeOut,
    MealPlanOut,
)

VALID_GENDERS = frozenset({"male", "female", "other"})
VALID_ACTIVITY_LEVELS = frozenset({"sedentary", "light", "moderate", "active"})
VALID_GOALS = frozenset({"lose", "maintain", "gain"})


def validate_health_profile_input(data: HealthProfileUpsert) -> dict:
    """Validates health profile bounds and enums, raising clear HTTP 400 errors."""
    if not math.isfinite(data.height_cm) or not (100.0 <= data.height_cm <= 250.0):
        raise BadRequestException("قد باید عددی بین ۱۰۰ تا ۲۵۰ سانتی‌متر باشد.")

    if not math.isfinite(data.weight_kg) or not (30.0 <= data.weight_kg <= 300.0):
        raise BadRequestException("وزن باید عددی بین ۳۰ تا ۳۰۰ کیلوگرم باشد.")

    gender_clean: str | None = None
    if data.gender is not None:
        gender_clean = data.gender.strip().lower()
        if gender_clean not in VALID_GENDERS:
            raise BadRequestException("مقدار جنسیت باید یکی از male، female یا other باشد.")

    current_year = date.today().year
    if data.birth_year is not None:
        if not (1900 <= data.birth_year <= current_year):
            raise BadRequestException(
                f"سال تولد باید بین ۱۹۰۰ تا {current_year} باشد."
            )

    activity_clean = data.activity_level.strip().lower()
    if activity_clean not in VALID_ACTIVITY_LEVELS:
        raise BadRequestException(
            "سطح فعالیت باید یکی از sedentary، light، moderate یا active باشد."
        )

    goal_clean = data.goal.strip().lower()
    if goal_clean not in VALID_GOALS:
        raise BadRequestException("هدف باید یکی از lose، maintain یا gain باشد.")

    return {
        "gender": gender_clean,
        "birth_year": data.birth_year,
        "height_cm": round(float(data.height_cm), 1),
        "weight_kg": round(float(data.weight_kg), 1),
        "activity_level": activity_clean,
        "goal": goal_clean,
    }


def get_health_profile(db: Session, user_id: int) -> UserHealthProfile:
    profile = db.get(UserHealthProfile, user_id)
    if profile is None:
        raise HealthProfileMissingException()
    return profile


def upsert_health_profile(
    db: Session,
    user_id: int,
    data: HealthProfileUpsert,
) -> UserHealthProfile:
    cleaned = validate_health_profile_input(data)
    now = utc_now_naive()

    profile = db.get(UserHealthProfile, user_id)
    if profile is None:
        profile = UserHealthProfile(
            user_id=user_id,
            updated_at=now,
            **cleaned,
        )
        db.add(profile)
    else:
        for field, value in cleaned.items():
            setattr(profile, field, value)
        profile.updated_at = now

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        profile = db.get(UserHealthProfile, user_id)
        if profile is None:
            raise
        for field, value in cleaned.items():
            setattr(profile, field, value)
        profile.updated_at = now
        db.commit()

    db.refresh(profile)
    return profile


def calculate_bmi(height_cm: float, weight_kg: float) -> BMIOut:
    """Deterministic BMI calculation with exact 18.5, 25.0, and 30.0 boundaries."""
    height_m = height_cm / 100.0
    bmi = round(weight_kg / (height_m ** 2), 1)

    if bmi < 18.5:
        category = "underweight"
    elif bmi < 25.0:
        category = "normal"
    elif bmi < 30.0:
        category = "overweight"
    else:
        category = "obese"

    min_healthy = round(18.5 * (height_m ** 2), 1)
    max_healthy = round(24.9 * (height_m ** 2), 1)

    return BMIOut(
        bmi=bmi,
        category=category,  # type: ignore[arg-type]
        healthy_weight_range_kg=HealthyWeightRangeOut(
            min=min_healthy,
            max=max_healthy,
        ),
    )


def format_meal_plan_out(record: MealPlan) -> MealPlanOut:
    validated = MealPlanOutput.model_validate(record.payload)
    return MealPlanOut(
        id=record.id,
        goal=validated.goal,
        daily_target_calories=validated.daily_target_calories,
        days=validated.days,
        notes=validated.notes,
        disclaimer=HEALTH_MEAL_PLAN_DISCLAIMER,
        created_at=record.created_at,
    )


def save_meal_plan(
    db: Session,
    user_id: int,
    plan: MealPlanOutput,
) -> MealPlan:
    record = MealPlan(
        user_id=user_id,
        payload=plan.model_dump(),
        created_at=utc_now_naive(),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def list_user_meal_plans(db: Session, user_id: int) -> list[MealPlanOut]:
    stmt = (
        select(MealPlan)
        .where(MealPlan.user_id == user_id)
        .order_by(MealPlan.created_at.desc(), MealPlan.id.desc())
    )
    records = list(db.scalars(stmt).all())
    return [format_meal_plan_out(rec) for rec in records]


def get_user_meal_plan(db: Session, user_id: int, plan_id: int) -> MealPlanOut:
    record = db.scalar(
        select(MealPlan).where(
            MealPlan.id == plan_id,
            MealPlan.user_id == user_id,
        )
    )
    if record is None:
        raise MealPlanNotFoundException()
    return format_meal_plan_out(record)
