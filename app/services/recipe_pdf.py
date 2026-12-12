
from io import BytesIO
from pathlib import Path

from fpdf import FPDF

from app.services.shopping_pdf import configure_persian_pdf_shaping


FONT_PATH = (
    Path(__file__).resolve().parents[1]
    / "assets"
    / "fonts"
    / "Vazir-FD-WOL.ttf"
)

PAGE_WIDTH = 180


def generate_recipe_pdf(recipe) -> bytes:
    """Generate a PDF containing all saved recipe information."""

    if not FONT_PATH.exists():
        raise FileNotFoundError(
            f"Persian font not found: {FONT_PATH}"
        )

    pdf = FPDF(
        orientation="P",
        unit="mm",
        format="A4",
    )

    pdf.set_margins(
        left=15,
        top=15,
        right=15,
    )

    pdf.set_auto_page_break(
        auto=True,
        margin=15,
    )

    pdf.add_page()

    pdf.add_font(
        family="Vazir",
        style="",
        fname=str(FONT_PATH),
    )

    configure_persian_pdf_shaping(pdf)

    # Document title
    pdf.set_font("Vazir", size=18)

    pdf.multi_cell(
        w=PAGE_WIDTH,
        h=15,
        text="دستور پخت غذا",
        align="C",
    )

    pdf.ln(5)

    # Recipe title
    pdf.set_font("Vazir", size=15)

    pdf.multi_cell(
        w=PAGE_WIDTH,
        h=12,
        text=recipe.title or "بدون عنوان",
        align="R",
    )

    # Recipe summary
    if recipe.summary:
        pdf.set_font("Vazir", size=11)

        pdf.multi_cell(
            w=PAGE_WIDTH,
            h=9,
            text=f"توضیحات: {recipe.summary}",
            align="R",
        )

    pdf.ln(3)

    # General information
    pdf.set_font("Vazir", size=11)
    difficulty_labels = {"easy": "آسان", "medium": "متوسط", "hard": "سخت"}
    difficulty_fa = difficulty_labels.get(str(recipe.difficulty).lower(), recipe.difficulty)

    information = [
        f"زمان پخت: {recipe.cooking_time} دقیقه",
        f"درجه سختی: {difficulty_fa}",
        f"تعداد وعده: {recipe.servings}",
    ]

    for item in information:
        pdf.multi_cell(
            w=PAGE_WIDTH,
            h=9,
            text=item,
            align="R",
        )

    pdf.ln(5)

    # Ingredients section
    pdf.set_font("Vazir", size=14)

    pdf.multi_cell(
        w=PAGE_WIDTH,
        h=11,
        text="مواد اولیه",
        align="R",
    )

    pdf.set_font("Vazir", size=11)

    for item in recipe.ingredients or []:
        name = item.get("name", "")
        amount = item.get("amount", "")
        unit = item.get("unit", "")

        ingredient_text = f"{name}: {amount} {unit}"

        pdf.multi_cell(
            w=PAGE_WIDTH,
            h=9,
            text=ingredient_text,
            align="R",
        )

    pdf.ln(5)

    # Cooking steps section
    pdf.set_font("Vazir", size=14)

    pdf.multi_cell(
        w=PAGE_WIDTH,
        h=11,
        text="مراحل پخت",
        align="R",
    )

    pdf.set_font("Vazir", size=11)

    for index, step in enumerate(recipe.steps or [], start=1):
        pdf.multi_cell(
            w=PAGE_WIDTH,
            h=9,
            text=f"{index}. {step}",
            align="R",
        )

        pdf.ln(2)

    # Nutrition section
    if recipe.nutrition:
        pdf.ln(5)

        pdf.set_font("Vazir", size=14)

        pdf.multi_cell(
            w=PAGE_WIDTH,
            h=11,
            text="ارزش غذایی",
            align="R",
        )

        pdf.set_font("Vazir", size=11)

        nutrition_labels = {
            "calories": "کالری",
            "protein_g": "پروتئین (گرم)",
            "fiber_g": "فیبر (گرم)",
            "carbs_g": "کربوهیدرات (گرم)",
            "fat_g": "چربی (گرم)",
        }

        for key, value in recipe.nutrition.items():
            label = nutrition_labels.get(key, key)
            pdf.multi_cell(
                w=PAGE_WIDTH,
                h=9,
                text=f"{label}: {value}",
                align="R",
            )

    # Footer
    pdf.ln(8)

    pdf.set_font("Vazir", size=9)

    pdf.multi_cell(
        w=PAGE_WIDTH,
        h=8,
        text="تهیه شده توسط سامانه سفره‌یار",
        align="C",
    )

    output = BytesIO()
    pdf.output(output)

    return output.getvalue()
