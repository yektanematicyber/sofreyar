
from pathlib import Path

from fpdf import FPDF


FONT_PATH = (
    Path(__file__).resolve().parent.parent
    / "assets"
    / "fonts"
    / "Vazirmatn-Regular.ttf"
)


def generate_shopping_pdf(
    recipe_title: str,
    missing_items: list[dict],
) -> bytes:

    if not FONT_PATH.exists():
        raise FileNotFoundError(
            f"Persian font not found: {FONT_PATH}"
        )

    pdf = FPDF()
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=15)

    pdf.add_font(
        family="Vazirmatn",
        style="",
        fname=str(FONT_PATH),
    )

    pdf.add_page()

    # فعال‌سازی شکل‌دهی حروف فارسی و راست‌چین
    pdf.set_text_shaping(
        use_shaping_engine=True,
        direction="rtl",
        script="arab",
    )

    # عنوان
    pdf.set_font("Vazirmatn", size=20)
    pdf.set_text_color(35, 75, 58)
    pdf.cell(
        w=0,
        h=15,
        text="لیست خرید سفره‌یار",
        align="C",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.set_font("Vazirmatn", size=12)
    pdf.set_text_color(70, 70, 70)
    pdf.multi_cell(
        w=pdf.epw,
        h=9,
        text=f"دستور غذا: {recipe_title}",
        align="R",
    )

    pdf.ln(5)

    # تیتر لیست
    pdf.set_fill_color(232, 241, 235)
    pdf.set_text_color(35, 75, 58)
    pdf.set_font("Vazirmatn", size=13)

    pdf.cell(
        w=pdf.epw,
        h=12,
        text="مواد موردنیاز برای خرید",
        align="R",
        fill=True,
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.ln(3)

    if not missing_items:
        pdf.set_font("Vazirmatn", size=12)
        pdf.set_text_color(40, 120, 75)
        pdf.multi_cell(
            w=pdf.epw,
            h=10,
            text="تمام مواد لازم این دستور غذا در انبار شما موجود است.",
            align="R",
        )
    else:
        for index, item in enumerate(missing_items, start=1):
            pdf.set_fill_color(
                248 if index % 2 else 240,
                247 if index % 2 else 245,
                240 if index % 2 else 242,
            )

            pdf.set_text_color(45, 55, 48)
            pdf.set_font("Vazirmatn", size=11)

            text = (
                f"{index}. {item['name']}  -  "
                f"{item['amount']:g} {item['unit']}"
            )

            pdf.multi_cell(
                w=pdf.epw,
                h=11,
                text=text,
                align="R",
                fill=True,
            )

    pdf.ln(8)
    pdf.set_font("Vazirmatn", size=9)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(
        w=pdf.epw,
        h=8,
        text="تهیه شده توسط سامانه سفره‌یار",
        align="C",
    )

    return bytes(pdf.output())
