from dataclasses import dataclass
from datetime import date
import re
from typing import Iterable

from app.llm.interface import MealType, PantryItemInput, Recipe, RecipeIngredient

RULES_VERSION = "r2"

# Safe descriptive tokens that can be stripped when matching ingredients without
# conflating distinct foods (e.g. "سفید" in "پیاز سفید", "تازه" in "اسفناج تازه").
_SAFE_MODIFIER_TOKENS = frozenset(
    {
        "تازه",
        "خرد",
        "شده",
        "رنده",
        "نگینی",
        "پخته",
        "ساده",
        "محلی",
        "خانگی",
        "مجلسی",
        "ارگانیک",
        "درجه",
        "یک",
        "رسمی",
        "سفید",
        "کم",
        "چرب",
        "کمچرب",
        "پر",
        "پرچرب",
        "معمولی",
        "طارم",
        "ایرانی",
        "هاشمی",
        "دمسیاه",
        "پاستوریزه",
        "لاکتیکی",
        "مایع",
        "نباتی",
        "آفتابگردان",
        "خشک",
        "دمکرده",
        "دم",
        "کرده",
        "سرد",
        "گرم",
        "پلوئی",
        "پلویی",
        "طبیعی",
        "پرک",
        "حبه",
        "مغز",
        "لیقوان",
        "فتا",
        "صبحانه",
        "چکیده",
        "همزده",
        "بوته",
        "ای",
        "بوتهای",
        "گلخانه",
        "گلخانهای",
        "سنگک",
        "بربری",
        "لواش",
        "تافتون",
        "تست",
        "عسگری",
    }
)

# Explicit canonical root mappings on compact normalized text (spaces removed).
# Keep truly distinct ingredients strictly separated (e.g., شیر != ماست, سیب != سیب زمینی,
# رب گوجه != گوجه فرنگی, خیارشور != خیار, پنیر پیتزا != پنیر).
_CANONICAL_COMPACT_MAP: dict[str, str] = {
    "گوجه": "گوجه فرنگی",
    "گوجهفرنگی": "گوجه فرنگی",
    "گوجهگیلاسی": "گوجه فرنگی",
    "گوجهمینیاتوری": "گوجه فرنگی",
    "رب": "رب گوجه فرنگی",
    "ربگوجه": "رب گوجه فرنگی",
    "ربگوجهفرنگی": "رب گوجه فرنگی",
    "خیار": "خیار",
    "خیاربوتهای": "خیار",
    "خیاربوته": "خیار",
    "خیارمجلسی": "خیار",
    "خیاررسمی": "خیار",
    "خیارگلخانهای": "خیار",
    "خیارشور": "خیار شور",
    "تخممرغ": "تخم مرغ",
    "تخممرغمحلی": "تخم مرغ",
    "تخممرغرسمی": "تخم مرغ",
    "سیبزمینی": "سیب زمینی",
    "سیب": "سیب",
    "سیبقرمز": "سیب",
    "سیبزرد": "سیب",
    "سیبسبز": "سیب",
    "سیبدرختی": "سیب",
    "مرغ": "مرغ",
    "سینهمرغ": "مرغ",
    "رانمرغ": "مرغ",
    "فیلهمرغ": "مرغ",
    "گوشتمرغ": "مرغ",
    "سینهمرغپخته": "مرغ",
    "مرغپخته": "مرغ",
    "ماست": "ماست",
    "ماستکمچرب": "ماست",
    "ماستپرچرب": "ماست",
    "ماستچکیده": "ماست",
    "ماستهمزده": "ماست",
    "ماستساده": "ماست",
    "ماستمحلی": "ماست",
    "شیر": "شیر",
    "شیرکمچرب": "شیر",
    "شیرپرچرب": "شیر",
    "شیرپاستوریزه": "شیر",
    "شیرتازه": "شیر",
    "شیرنارگیل": "شیر نارگیل",
    "شیربادام": "شیر بادام",
    "پنیر": "پنیر",
    "پنیرلیقوان": "پنیر",
    "پنیرسفید": "پنیر",
    "پنیرفتا": "پنیر",
    "پنیرصبحانه": "پنیر",
    "پنیرخامهای": "پنیر خامه ای",
    "پنیرپیتزا": "پنیر پیتزا",
    "پنیرموزارلا": "پنیر پیتزا",
    "برنج": "برنج",
    "برنجطارم": "برنج",
    "برنجایرانی": "برنج",
    "برنجهاشمی": "برنج",
    "برنجدمسیاه": "برنج",
    "برنجسفید": "برنج",
    "عدس": "عدس",
    "عدسسبز": "عدس",
    "عدسقرمز": "عدس",
    "دالعدس": "عدس",
    "لوبیا": "لوبیا",
    "لوبیاچیتی": "لوبیا",
    "لوبیاقرمز": "لوبیا",
    "لوبیاسفید": "لوبیا",
    "پیاز": "پیاز",
    "پیازسفید": "پیاز",
    "پیازقرمز": "پیاز",
    "پیاززرد": "پیاز",
    "پیازچه": "پیازچه",
    "نان": "نان",
    "نانسنگک": "نان",
    "نانبربری": "نان",
    "نانلواش": "نان",
    "نانتافتون": "نان",
    "نانتست": "نان",
    "روغن": "روغن مایع",
    "روغنمایع": "روغن مایع",
    "روغننباتی": "روغن مایع",
    "روغنآفتابگردان": "روغن مایع",
    "روغنپختوپز": "روغن مایع",
    "روغنزیتون": "روغن زیتون",
    "گردو": "گردو",
    "گردوخردشده": "گردو",
    "مغزگردو": "گردو",
    "اسفناج": "اسفناج",
    "اسفناجتازه": "اسفناج",
    "نعنا": "نعنا",
    "نعناع": "نعنا",
    "نعناخشک": "نعنا",
    "نعناعخشک": "نعنا",
    "نعناتازه": "نعنا",
    "سیر": "سیر",
    "سیرتازه": "سیر",
    "حبهسیر": "سیر",
    "کشمش": "کشمش",
    "کشمشپلویی": "کشمش",
    "عسل": "عسل",
    "عسلطبیعی": "عسل",
    "جودوسر": "جو دو سر",
    "جودوسرپرک": "جو دو سر",
    "تنماهی": "تن ماهی",
    "کنسروتنماهی": "تن ماهی",
    "سبزیکوکو": "سبزی کوکو",
    "سبزیخوردن": "سبزی خوردن",
    "سبزیآش": "سبزی آش",
    "سبزیمعطر": "سبزی معطر",
    "کره": "کره",
    "زرشک": "زرشک",
    "زعفران": "زعفران",
    "زردچوبه": "زردچوبه",
    "دارچین": "دارچین",
    "نمک": "نمک",
    "فلفلسیاه": "فلفل سیاه",
    "فلفلدلمهای": "فلفل دلمه ای",
    "ماکارونی": "ماکارونی",
    "پاستا": "ماکارونی",
    "پاستاپنه": "ماکارونی",
    "اسپاگتی": "ماکارونی",
    "بادمجان": "بادمجان",
    "قارچ": "قارچ",
    "جو": "جو",
    "جوپوستکنده": "جو",
    "بلغورجو": "جو",
    "شکر": "شکر",
    "گلاب": "گلاب",
    "موز": "موز",
    "خرما": "خرما",
    "بادام": "بادام",
    "گوشتچرخکرده": "گوشت چرخ کرده",
    "گوشت": "گوشت",
    "آرد": "آرد",
    "آردبرنج": "آرد برنج",
    "آردگندم": "آرد",
    "کشک": "کشک",
}

# Preserve distinct compound phrases before stripping modifier words (like "قرمز", "سفید", "پخته", "فرنگی")
_PROTECTED_COMPOUNDS = frozenset(
    {
        "سیب زمینی",
        "گوجه فرنگی",
        "رب گوجه فرنگی",
        "خیار شور",
        "شیر نارگیل",
        "شیر بادام",
        "پنیر پیتزا",
        "پنیر خامه ای",
        "روغن زیتون",
        "فلفل دلمه ای",
        "گوشت چرخ کرده",
        "آرد برنج",
        "سبزی کوکو",
        "سبزی خوردن",
        "سبزی آش",
        "جو دو سر",
        "تن ماهی",
    }
)

_UNIT_MAP: dict[str, tuple[str, float, str]] = {
    "g": ("mass", 1.0, "g"),
    "gr": ("mass", 1.0, "g"),
    "gram": ("mass", 1.0, "g"),
    "grams": ("mass", 1.0, "g"),
    "گرم": ("mass", 1.0, "g"),
    "kg": ("mass", 1000.0, "g"),
    "kilogram": ("mass", 1000.0, "g"),
    "کیلو": ("mass", 1000.0, "g"),
    "کیلوگرم": ("mass", 1000.0, "g"),
    "ml": ("volume", 1.0, "ml"),
    "cc": ("volume", 1.0, "ml"),
    "میلی لیتر": ("volume", 1.0, "ml"),
    "میلیلیتر": ("volume", 1.0, "ml"),
    "l": ("volume", 1000.0, "ml"),
    "liter": ("volume", 1000.0, "ml"),
    "litre": ("volume", 1000.0, "ml"),
    "لیتر": ("volume", 1000.0, "ml"),
    "piece": ("count", 1.0, "piece"),
    "pieces": ("count", 1.0, "piece"),
    "pc": ("count", 1.0, "piece"),
    "pcs": ("count", 1.0, "piece"),
    "عدد": ("count", 1.0, "piece"),
    "دانه": ("count", 1.0, "piece"),
    "حبه": ("count", 1.0, "piece"),
    "برگ": ("count", 1.0, "piece"),
    "بسته": ("count", 1.0, "piece"),
}


def normalize_persian_text(text: str) -> str:
    """Normalizes Persian/Arabic characters, ZWNJ, diacritics, punctuation, and whitespace."""
    if not text:
        return ""
    s = text.strip().lower()
    # Persian/Arabic character normalization
    s = s.replace("\u0643", "\u06a9")  # Arabic Kaf -> Persian Kaf
    s = s.replace("\u064a", "\u06cc")  # Arabic Yeh -> Persian Yeh
    s = s.replace("\u0649", "\u06cc")  # Alef Maksura -> Persian Yeh
    s = s.replace("\u0623", "\u0627").replace("\u0625", "\u0627")  # Alef with hamza -> Alef
    s = s.replace("\u0629", "\u0647")  # Teh Marbuta -> Heh
    # Remove Arabic diacritics and tatweel
    s = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", s)
    # Convert ZWNJ and punctuation into spaces
    s = s.replace("\u200c", " ")
    s = re.sub(r"[^\w\s\u0600-\u06ff]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def canonicalize_ingredient(name: str) -> str:
    """Returns canonical ingredient identity handling aliases and safe modifiers."""
    norm = normalize_persian_text(name)
    if not norm:
        return ""

    compact = norm.replace(" ", "")
    if compact in _CANONICAL_COMPACT_MAP:
        return _CANONICAL_COMPACT_MAP[compact]

    # Check exact protected compounds
    if norm in _PROTECTED_COMPOUNDS:
        return norm

    # Strip safe descriptive tokens only if the result is non-empty and not altering protected compounds
    tokens = norm.split()
    filtered = [t for t in tokens if t not in _SAFE_MODIFIER_TOKENS]
    if filtered:
        stripped_norm = " ".join(filtered)
        stripped_compact = stripped_norm.replace(" ", "")
        if stripped_compact in _CANONICAL_COMPACT_MAP:
            return _CANONICAL_COMPACT_MAP[stripped_compact]
        if stripped_norm in _PROTECTED_COMPOUNDS:
            return stripped_norm
        # Only use stripped form when it wasn't reduced from a protected distinct compound
        if norm not in _PROTECTED_COMPOUNDS and len(filtered) >= 1:
            # Guard: do not strip "زمینی" or "شور" etc. (already excluded from safe tokens)
            return stripped_norm

    return norm


def _expand_pantry_entry_keys(name: str) -> list[str]:
    """Extracts canonical keys from a pantry item name, splitting explicit spice/herb pairs joined by 'و'."""
    canonical = canonicalize_ingredient(name)
    keys = [canonical] if canonical else []
    norm = normalize_persian_text(name)
    if " و " in norm:
        parts = [p.strip() for p in norm.split(" و ") if p.strip()]
        # Split combined condiment/herb entries (e.g. "دارچین و زردچوبه", "نمک و فلفل سیاه")
        if len(parts) >= 2 and all(len(p.split()) <= 2 for p in parts):
            for part in parts:
                part_canon = canonicalize_ingredient(part)
                if part_canon and part_canon not in keys:
                    keys.append(part_canon)
    return keys


def normalize_unit(unit: str) -> tuple[str, float, str]:
    """Maps a unit string to (family, multiplier_to_base, canonical_unit)."""
    norm = normalize_persian_text(unit)
    if norm in _UNIT_MAP:
        return _UNIT_MAP[norm]
    compact = norm.replace(" ", "")
    if compact in _UNIT_MAP:
        return _UNIT_MAP[compact]
    return (f"other:{norm}", 1.0, norm or "unit")


@dataclass
class _PantryAggregate:
    display_name: str
    family_totals: dict[str, float]
    any_nonzero: bool


def _build_pantry_index(pantry_items: Iterable[PantryItemInput]) -> dict[str, _PantryAggregate]:
    """Builds trusted canonical pantry lookup aggregating quantities per unit family."""
    today = date.today()
    index: dict[str, _PantryAggregate] = {}

    for item in pantry_items:
        # Defense-in-depth food safety: ignore expired items even if passed directly to service
        if item.expiry_date is not None and item.expiry_date < today:
            continue
        if item.quantity <= 0:
            continue

        family, factor, _ = normalize_unit(item.unit)
        base_qty = float(item.quantity) * factor

        for key in _expand_pantry_entry_keys(item.name):
            if key not in index:
                index[key] = _PantryAggregate(
                    display_name=item.name,
                    family_totals={family: base_qty},
                    any_nonzero=True,
                )
            else:
                agg = index[key]
                agg.family_totals[family] = agg.family_totals.get(family, 0.0) + base_qty
                agg.any_nonzero = True

    return index


# ==============================================================================
# Centralized Semantic Meal-Type Classifier
# ==============================================================================

_RICE_AND_HEAVY_MAIN_SIGNALS = (
    "پلو",
    "چلو",
    "کته",
    "دمی",
    "ته چین",
    "ته‌چین",
    "تهدیگ",
    "استانبولی",
    "زرشک پلو",
    "عدس پلو",
    "باقالی پلو",
    "لوبیا پلو",
    "بریانی",
    "خورشت",
    "خورش",
    "قرمه سبزی",
    "قیمه",
    "فسنجان",
    "آبگوشت",
    "دیزی",
    "کله پاچه",
    "قلیه",
    "کباب",
    "کوفته",
    "دلمه",
    "لازانیا",
    "ماکارونی",
)

_BREAKFAST_ONLY_OR_LIGHT_SNACK_SIGNALS = (
    "نیمرو",
    "فرنی",
    "کاچی",
    "پنکیک",
    "وافل",
    "اوتمیل",
    "اسموتی",
    "شیک",
    "شیر و خرما",
    "سیب و گردو",
    "سالاد میوه",
    "گرانولا",
    "نان و پنیر",
    "مربا",
    "شله زرد",
)

_DINNER_SAVORY_SIGNALS = (
    "کوکو",
    "سوپ",
    "آش",
    "کشک بادمجان",
    "میرزا قاسمی",
    "میرزاقاسمی",
    "کتلت",
    "شامی",
    "پاستا",
    "پیتزا",
    "الویه",
    "سالاد مرغ",
    "ماست و مرغ خنک",
    "ساندویچ",
)


def _contains_any(text: str, terms: tuple[str, ...]) -> str | None:
    for term in terms:
        norm_term = normalize_persian_text(term)
        if norm_term and norm_term in text:
            return term
    return None


def validate_meal_type_semantics(recipe: Recipe, target_meal_type: MealType) -> tuple[bool, str]:
    """Classifies the semantic meal category of a recipe and checks compatibility with target_meal_type.

    Analyzes dish archetypes, core ingredient pairings (such as rice + meat/stew),
    cooking time, and caloric density rather than relying only on single forbidden words.
    """
    title_norm = normalize_persian_text(recipe.title)
    summary_norm = normalize_persian_text(recipe.summary)
    combined_text = f"{title_norm} {summary_norm}"

    ing_canonicals = {canonicalize_ingredient(ing.name) for ing in recipe.ingredients}

    has_rice_ing = "برنج" in ing_canonicals
    has_heavy_protein_ing = bool(ing_canonicals & {"مرغ", "گوشت", "گوشت چرخ کرده", "ماهی", "تن ماهی"})
    has_sweet_breakfast_ing = bool(ing_canonicals & {"عسل", "موز", "خرما", "جو دو سر", "گلاب"})

    rice_or_stew_match = _contains_any(combined_text, _RICE_AND_HEAVY_MAIN_SIGNALS)
    light_breakfast_snack_match = _contains_any(combined_text, _BREAKFAST_ONLY_OR_LIGHT_SNACK_SIGNALS)
    dinner_savory_match = _contains_any(combined_text, _DINNER_SAVORY_SIGNALS)

    # Semantic main-dish rice+protein signature catches generic titles like "بشقاب سرآشپز"
    is_rice_protein_main_dish = has_rice_ing and has_heavy_protein_ing
    is_heavy_dinner_only_dish = bool(
        _contains_any(
            title_norm,
            (
                "ماکارونی",
                "پاستا",
                "لازانیا",
                "پیتزا",
                "کشک بادمجان",
                "میرزاقاسمی",
                "میرزا قاسمی",
                "کتلت",
                "شامی",
                "کوکو سبزی",
                "کوکو سیب زمینی",
                "سوپ جو",
                "آش رشته",
                "الویه",
                "ماست و مرغ خنک",
            ),
        )
    )

    if target_meal_type == "breakfast":
        if rice_or_stew_match:
            return False, f"دستور «{recipe.title}» جزو غذاهای برنجی/خورشتی ({rice_or_stew_match}) است و برای وعده صبحانه مناسب نیست."
        if is_rice_protein_main_dish:
            return False, f"دستور «{recipe.title}» ترکیبی سنگین از برنج و گوشت/مرغ است و با وعده صبحانه سازگار نیست."
        if is_heavy_dinner_only_dish:
            return False, f"دستور «{recipe.title}» مناسب ناهار یا شام است و با وعده صبحانه سازگار نیست."
        if recipe.time_minutes > 45 and not _contains_any(combined_text, ("عدسی", "حلیم", "خوراک لوبیا")):
            return False, f"زمان پخت طولانی ({recipe.time_minutes} دقیقه) برای یک صبحانه مناسب نیست."
        if recipe.nutrition.calories > 650:
            return False, f"کالری و سنگینی غذا ({recipe.nutrition.calories}) با وعده صبحانه همخوانی ندارد."
        return True, ""

    if target_meal_type == "snack":
        if rice_or_stew_match:
            return False, f"دستور «{recipe.title}» غذای سنگین ({rice_or_stew_match}) است و برای میان‌وعده مناسب نیست."
        if is_rice_protein_main_dish:
            return False, f"دستور «{recipe.title}» غذای اصلی با برنج و پروتئین است و برای میان‌وعده مناسب نیست."
        if is_heavy_dinner_only_dish and not _contains_any(title_norm, ("کوکو", "ساندویچ")):
            return False, f"دستور «{recipe.title}» یک غذای اصلی کامل است و مناسب میان‌وعده نیست."
        if recipe.time_minutes > 40 or recipe.nutrition.calories > 450:
            return False, f"میان‌وعده نباید بیش از ۴۰ دقیقه پخت یا بالای ۴۵۰ کالری داشته باشد."
        return True, ""

    if target_meal_type == "lunch":
        if light_breakfast_snack_match:
            return False, f"دستور «{recipe.title}» یک گزینه سبک صبحانه/میان‌وعده ({light_breakfast_snack_match}) است و برای ناهار مناسب نیست."
        if "ماست و خیار" in title_norm or "ماست و نعنا" in title_norm:
            return False, f"دستور «{recipe.title}» پیش‌غذا یا میان‌وعده است و به تنهایی وعده ناهار محسوب نمی‌شود."
        if has_sweet_breakfast_ing and not has_heavy_protein_ing and not has_rice_ing and recipe.nutrition.calories < 350:
            return False, f"دستور «{recipe.title}» ترکیب شیرین صبحانه/میان‌وعده است و مناسب ناهار نیست."
        if recipe.nutrition.calories < 220 and not has_heavy_protein_ing and not has_rice_ing:
            return False, f"دستور «{recipe.title}» برای یک وعده ناهار کامل بیش از حد سبک است."
        return True, ""

    if target_meal_type == "dinner":
        if light_breakfast_snack_match and not dinner_savory_match:
            return False, f"دستور «{recipe.title}» یک گزینه سبک صبحانه/میان‌وعده ({light_breakfast_snack_match}) است و برای شام مناسب نیست."
        if has_sweet_breakfast_ing and not has_heavy_protein_ing and not has_rice_ing and recipe.nutrition.calories < 320:
            return False, f"دستور «{recipe.title}» میان‌وعده شیرین است و مناسب وعده شام نیست."
        if recipe.nutrition.calories < 180 and not has_heavy_protein_ing and not dinner_savory_match:
            return False, f"دستور «{recipe.title}» برای وعده شام بیش از حد کم‌حجم و سبک است."
        return True, ""

    return True, ""


# ==============================================================================
# Shared Recommendation Validator
# ==============================================================================

@dataclass
class ValidationResult:
    valid_recipes: list[Recipe]
    rejection_reasons: list[str]


def validate_and_normalize_recipes(
    recipes: list[Recipe],
    pantry_items: list[PantryItemInput],
    meal_type: MealType,
    require_detailed_steps: bool = True,
) -> ValidationResult:
    """Validates and normalizes recipes against trusted pantry data and meal-type rules.

    Never trusts LLM-supplied `in_pantry`, `uses`, or `missing` claims.
    Recalculates pantry overlap, detects partial quantity shortages, validates richness,
    enforces semantic meal-type compatibility, and filters out invalid/zero-match recipes.
    """
    pantry_index = _build_pantry_index(pantry_items)
    valid_recipes: list[Recipe] = []
    rejection_reasons: list[str] = []
    seen_titles: set[str] = set()

    for recipe in recipes:
        # 1. Deduplicate titles
        title_key = normalize_persian_text(recipe.title)
        if not title_key or len(recipe.title.strip()) < 3:
            rejection_reasons.append("عنوان دستور پخت نامعتبر یا خالی است.")
            continue
        if title_key in seen_titles:
            rejection_reasons.append(f"دستور «{recipe.title}» تکراری است.")
            continue

        # 2. Plausibility & detail richness validation
        if len(recipe.summary.strip()) < 20:
            rejection_reasons.append(f"توضیحات خلاصه دستور «{recipe.title}» بیش از حد کوتاه است.")
            continue

        non_empty_steps = [s.strip() for s in recipe.steps if s and len(s.strip()) >= 8]
        min_steps = 4 if require_detailed_steps else 1
        if len(non_empty_steps) < min_steps:
            rejection_reasons.append(
                f"دستور «{recipe.title}» فقط {len(non_empty_steps)} مرحله دارد؛ حداقل ۴ تا ۸ مرحله کامل و آموزشی لازم است."
            )
            continue

        if not recipe.ingredients:
            rejection_reasons.append(f"دستور «{recipe.title}» فاقد لیست مواد لازم است.")
            continue

        if recipe.time_minutes <= 0 or recipe.servings <= 0 or recipe.nutrition.calories <= 0:
            rejection_reasons.append(f"مقادیر زمانی یا تغذیه‌ای دستور «{recipe.title}» نامعتبر است.")
            continue

        # 3. Semantic meal-type compatibility validation
        meal_ok, meal_reason = validate_meal_type_semantics(recipe, meal_type)
        if not meal_ok:
            rejection_reasons.append(meal_reason)
            continue

        # 4. Trusted recalculation of ingredients, uses, missing, and quantity checks
        recalculated_ingredients: list[RecipeIngredient] = []
        recalculated_uses: list[str] = []
        recalculated_missing: list[str] = []

        for ing in recipe.ingredients:
            canon = canonicalize_ingredient(ing.name)
            agg = pantry_index.get(canon)

            if agg is None or not agg.any_nonzero:
                recalculated_ingredients.append(
                    RecipeIngredient(
                        name=ing.name,
                        amount=ing.amount,
                        unit=ing.unit,
                        in_pantry=False,
                    )
                )
                if ing.name not in recalculated_missing:
                    recalculated_missing.append(ing.name)
                continue

            req_family, req_factor, _ = normalize_unit(ing.unit)
            req_base = float(ing.amount) * req_factor

            if req_family in agg.family_totals:
                avail_base = agg.family_totals[req_family]
                if avail_base >= req_base * 0.99:
                    # Full availability in pantry
                    recalculated_ingredients.append(
                        RecipeIngredient(
                            name=ing.name,
                            amount=ing.amount,
                            unit=ing.unit,
                            in_pantry=True,
                        )
                    )
                    if agg.display_name not in recalculated_uses:
                        recalculated_uses.append(agg.display_name)
                else:
                    # Partial shortage detected: item is used, but shortage is reported in missing
                    shortage = round((req_base - avail_base) / req_factor, 2)
                    recalculated_ingredients.append(
                        RecipeIngredient(
                            name=ing.name,
                            amount=ing.amount,
                            unit=ing.unit,
                            in_pantry=False,
                        )
                    )
                    if agg.display_name not in recalculated_uses:
                        recalculated_uses.append(agg.display_name)
                    shortage_str = f"{ing.name} (کسری {shortage:g} {ing.unit})"
                    if shortage_str not in recalculated_missing:
                        recalculated_missing.append(shortage_str)
            else:
                # Different unit family (e.g., piece vs gram for produce): count as present if available > 0
                recalculated_ingredients.append(
                    RecipeIngredient(
                        name=ing.name,
                        amount=ing.amount,
                        unit=ing.unit,
                        in_pantry=True,
                    )
                )
                if agg.display_name not in recalculated_uses:
                    recalculated_uses.append(agg.display_name)

        # Reject recipes with zero genuine usable pantry overlap
        if not recalculated_uses:
            rejection_reasons.append(
                f"دستور «{recipe.title}» از هیچ‌یک از مواد سالم و موجود در انبار کاربر استفاده نکرده است."
            )
            continue

        # Construct normalized validated Recipe with recalculated trusted fields
        validated_recipe = Recipe(
            title=recipe.title.strip(),
            summary=recipe.summary.strip(),
            emoji=recipe.emoji,
            time_minutes=recipe.time_minutes,
            difficulty=recipe.difficulty,
            servings=recipe.servings,
            ingredients=recalculated_ingredients,
            uses=recalculated_uses,
            missing=recalculated_missing,
            steps=non_empty_steps,
            nutrition=recipe.nutrition,
        )
        seen_titles.add(title_key)
        valid_recipes.append(validated_recipe)

    return ValidationResult(
        valid_recipes=valid_recipes,
        rejection_reasons=rejection_reasons,
    )
