from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.llm.interface import (
    ActivityLevel,
    Gender,
    HealthGoal,
    MealPlanDay,
)

HEALTH_MEAL_PLAN_DISCLAIMER = (
    "این برنامه پزشکی نیست و با پزشک یا متخصص تغذیه مشورت کنید."
)

BMICategory = Literal["underweight", "normal", "overweight", "obese"]


class HealthProfileUpsert(BaseModel):
    """Input payload for PUT /health/profile (range/enum checks return HTTP 400)."""

    gender: str | None = Field(default=None, description="جنسیت: male, female, other (اختیاری)")
    birth_year: int | None = Field(default=None, description="سال تولد میلادی (اختیاری)")
    height_cm: float = Field(..., description="قد به سانتی‌متر (بین ۱۰۰ تا ۲۵۰)")
    weight_kg: float = Field(..., description="وزن به کیلوگرم (بین ۳۰ تا ۳۰۰)")
    activity_level: str = Field(..., description="سطح فعالیت: sedentary, light, moderate, active")
    goal: str = Field(..., description="هدف: lose, maintain, gain")

    model_config = ConfigDict(extra="forbid")


class HealthProfileOut(BaseModel):
    user_id: int
    gender: Gender | None = None
    birth_year: int | None = None
    height_cm: float
    weight_kg: float
    activity_level: ActivityLevel
    goal: HealthGoal
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class HealthyWeightRangeOut(BaseModel):
    min: float = Field(..., description="حداقل وزن سالم (کیلوگرم) برای BMI 18.5")
    max: float = Field(..., description="حداکثر وزن سالم (کیلوگرم) برای BMI 24.9")


class BMIOut(BaseModel):
    bmi: float = Field(..., description="شاخص توده بدنی (گرد شده به یک رقم اعشار)")
    category: BMICategory = Field(..., description="دسته BMI: underweight, normal, overweight, obese")
    healthy_weight_range_kg: HealthyWeightRangeOut


class MealPlanCreateRequest(BaseModel):
    days: int = Field(default=3, ge=1, le=7, description="تعداد روزهای برنامه غذایی (۱ تا ۷)")
    goal: HealthGoal | None = Field(
        default=None,
        description="هدف اختیاری (در صورت عدم ارسال، از هدف پروفایل سلامت استفاده می‌شود)",
    )

    model_config = ConfigDict(extra="forbid")


class MealPlanOut(BaseModel):
    id: int
    goal: HealthGoal
    daily_target_calories: int
    days: list[MealPlanDay]
    notes: str | None = None
    disclaimer: str = HEALTH_MEAL_PLAN_DISCLAIMER
    created_at: datetime
