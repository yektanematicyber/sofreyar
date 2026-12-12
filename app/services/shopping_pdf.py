
import importlib.util
import logging
from io import BytesIO
from pathlib import Path
from typing import Any, Sequence

from fpdf import FPDF

logger = logging.getLogger("safreyar.pdf")

FONT_PATH = (
    Path(__file__).resolve().parents[1]
    / "assets"
    / "fonts"
    / "Vazir-FD-WOL.ttf"
)


def configure_persian_pdf_shaping(pdf: FPDF) -> None:
    """Enables RTL Arabic/Persian text shaping when uharfbuzz is available."""
    if importlib.util.find_spec("uharfbuzz") is not None:
        pdf.set_text_shaping(use_shaping_engine=True, direction="rtl", script="arab")
    else:
        logger.warning(
            "uharfbuzz is not installed; generating PDF without HarfBuzz RTL shaping."
        )


UNIT_LABELS: dict[str, str] = {
    "g": "گرم",
    "kg": "کیلوگرم",
    "ml": "میلی‌لیتر",
    "l": "لیتر",
    "piece": "عدد",
}


def _format_quantity(quantity: Any, unit: str | None) -> str:
    if quantity is None:
        return ""
    qty_num = float(quantity)
    qty_str = f"{qty_num:g}"
    if not unit:
        return qty_str
    unit_label = UNIT_LABELS.get(unit.strip().lower(), unit)
    return f"{qty_str} {unit_label}".strip()


def format_shopping_item_line(index: int, item: Any) -> str:
    """Formats a single shopping item line using glyphs supported by Vazir-FD-WOL."""
    name = item.get("name") if isinstance(item, dict) else item.name
    quantity = item.get("quantity") if isinstance(item, dict) else item.quantity
    unit = item.get("unit") if isinstance(item, dict) else item.unit
    is_checked = (
        bool(item.get("is_checked", False))
        if isinstance(item, dict)
        else bool(item.is_checked)
    )

    qty_part = _format_quantity(quantity, unit)
    line = f"{index}. {name}"
    if qty_part:
        line = f"{line}: {qty_part}"
    if is_checked:
        line = f"{line}، خریداری شده"
    return line


def generate_shopping_pdf(
    items: Sequence[Any],
    title: str = "لیست خرید سفره‌یار",
) -> bytes:
    """Generates a Persian RTL PDF for the user's shopping list items."""
    if not FONT_PATH.exists():
        raise FileNotFoundError(f"Persian font not found: {FONT_PATH}")

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=15)

    pdf.add_font(family="Vazir", style="", fname=str(FONT_PATH))
    pdf.add_page()
    configure_persian_pdf_shaping(pdf)

    pdf.set_font("Vazir", size=20)
    pdf.set_text_color(35, 75, 58)
    pdf.cell(
        w=0,
        h=15,
        text=title,
        align="C",
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.ln(4)
    pdf.set_fill_color(232, 241, 235)
    pdf.set_text_color(35, 75, 58)
    pdf.set_font("Vazir", size=13)
    pdf.cell(
        w=pdf.epw,
        h=12,
        text="اقلام لیست خرید",
        align="R",
        fill=True,
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)

    if not items:
        pdf.set_font("Vazir", size=12)
        pdf.set_text_color(40, 120, 75)
        pdf.multi_cell(
            w=pdf.epw,
            h=10,
            text="لیست خرید شما در حال حاضر خالی است.",
            align="R",
        )
    else:
        for index, item in enumerate(items, start=1):
            is_checked = (
                bool(item.get("is_checked", False))
                if isinstance(item, dict)
                else bool(item.is_checked)
            )

            pdf.set_fill_color(
                248 if index % 2 else 240,
                247 if index % 2 else 245,
                240 if index % 2 else 242,
            )
            pdf.set_text_color(120, 120, 120) if is_checked else pdf.set_text_color(45, 55, 48)
            pdf.set_font("Vazir", size=11)

            text = format_shopping_item_line(index, item)

            pdf.multi_cell(
                w=pdf.epw,
                h=11,
                text=text,
                align="R",
                fill=True,
                new_x="LMARGIN",
                new_y="NEXT",
            )

    pdf.ln(8)
    pdf.set_font("Vazir", size=9)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(
        w=pdf.epw,
        h=8,
        text="تهیه شده توسط سامانه سفره‌یار",
        align="C",
    )

    output = BytesIO()
    pdf.output(output)
    return output.getvalue()
