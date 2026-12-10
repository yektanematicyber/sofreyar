
import re
from functools import lru_cache

import easyocr
import cv2
import numpy as np


DIGIT_MAP = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)


@lru_cache(maxsize=1)
def get_reader():
    return easyocr.Reader(["fa", "en"], gpu=False)


def extract_expiry_date(image_bytes: bytes) -> dict:
    reader = get_reader()

    # تبدیل عکس به آرایه قابل پردازش
    image_array = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(image_array, cv2.IMREAD_COLOR)

    if image is None:
        raise ValueError("Invalid image file")

    # استخراج متن همراه با موقعیت هر عبارت
    detected_lines = reader.readtext(
        image,
        detail=1,
        paragraph=False,
    )

    recognized_text = "\n".join(
        item[1] for item in detected_lines
    )

    normalized_text = recognized_text.translate(DIGIT_MAP)

    # الگوی تشخیص تاریخ
    date_pattern = (
        r"(?<!\d)"
        r"\d{2,4}\s*[/.-]\s*\d{1,2}"
        r"(?:\s*[/.-]\s*\d{1,4})?"
        r"(?!\d)"
    )

    date_candidates = re.findall(
        date_pattern,
        normalized_text,
    )

    date_candidates = [
        re.sub(r"\s+", "", date)
        for date in date_candidates
    ]

    date_candidates = list(dict.fromkeys(date_candidates))

    # کلمات مربوط به تاریخ انقضا
    expiry_keywords = [
        "EXP",
        "EXPIRY",
        "EXPIRES",
        "EXP DATE",
        "USE BY",
        "BEST BEFORE",
        "انقضا",
        "انقضای مصرف",
    ]

    # پیدا کردن تاریخ نزدیک به برچسب انقضا
    expiry_date = None

    for i, item in enumerate(detected_lines):
        text = item[1].upper()

        if any(keyword in text for keyword in expiry_keywords):
            # بررسی همان خط و دو خط بعدی
            nearby_text = " ".join(
                detected_lines[j][1]
                for j in range(i, min(i + 3, len(detected_lines)))
            )

            nearby_text = nearby_text.translate(DIGIT_MAP)

            found_dates = re.findall(
                date_pattern,
                nearby_text,
            )

            if found_dates:
                expiry_date = re.sub(r"\s+", "", found_dates[0])
                break

    # اگر فقط یک تاریخ وجود داشته باشد،
    # همان تاریخ را به‌عنوان پیشنهاد انقضا برمی‌گردانیم.
    if expiry_date is None and len(date_candidates) == 1:
        expiry_date = date_candidates[0]

    return {
        "recognized_text": recognized_text,
        "date_candidates": date_candidates,
        "expiry_date": expiry_date,
    }
