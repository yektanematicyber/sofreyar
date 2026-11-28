import json
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.llm.config import LLMConfig
from app.llm.gemini_client import (
    GeminiLLMService,
    _clean_json_text,
    _parse_and_validate_recipes,
)
from app.llm.interface import (
    LLMAuthenticationError,
    LLMInvalidRequestError,
    LLMInvalidResponse,
    LLMModelNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeout,
    PantryItemInput,
)
from app.llm.prompts import build_user_prompt
from app.llm.telemetry import log_llm_telemetry

SAMPLE_VALID_RECIPES_JSON = """[
  {
    "title": "املت سبزیجات و گوجه‌فرنگی",
    "summary": "یک املت خوش‌رنگ، گرم و بسیار مقوی برای وعده شام که با گوجه‌فرنگی تازه و تخم‌مرغ آماده می‌شود.",
    "emoji": "🍳",
    "time_minutes": 15,
    "difficulty": "easy",
    "servings": 2,
    "ingredients": [
      {"name": "تخم‌مرغ", "amount": 4.0, "unit": "piece", "in_pantry": true},
      {"name": "گوجه‌فرنگی", "amount": 3.0, "unit": "piece", "in_pantry": false}
    ],
    "uses": ["تخم‌مرغ"],
    "missing": ["گوجه‌فرنگی"],
    "steps": [
      "گوجه‌فرنگی‌ها را بشویید و به صورت نگینی بسیار ریز خرد یا رنده کنید.",
      "تابه را روی حرارت متوسط گرم کرده و گوجه‌ها را ۵ دقیقه تفت دهید تا آب اضافی آن‌ها کشیده شود.",
      "کمی روغن مایع، نمک و فلفل اضافه کرده و ۳ دقیقه روی حرارت ملایم هم بزنید تا سس غلیظ شود.",
      "تخم‌مرغ‌ها را روی سس گوجه بشکنید و به آرامی با سس ترکیب کنید.",
      "درب تابه را ۲ دقیقه بگذارید تا تخم‌مرغ ببندد و با نان تازه سرو نمایید."
    ],
    "nutrition": {
      "calories": 250,
      "protein_g": 14.0,
      "fiber_g": 2.0,
      "carbs_g": 8.0,
      "fat_g": 18.0
    }
  },
  {
    "title": "کوکو سبزی",
    "summary": "کوکوی اصیل، خوش‌عطر و پر از سبزیجات معطر ایرانی که بافتی سبک دارد و برای شام بسیار مناسب است.",
    "emoji": "🌿",
    "time_minutes": 25,
    "difficulty": "medium",
    "servings": 2,
    "ingredients": [
      {"name": "سبزی کوکو", "amount": 200.0, "unit": "g", "in_pantry": true},
      {"name": "تخم‌مرغ", "amount": 3.0, "unit": "piece", "in_pantry": true},
      {"name": "روغن مایع", "amount": 20.0, "unit": "ml", "in_pantry": false}
    ],
    "uses": ["سبزی کوکو", "تخم‌مرغ"],
    "missing": ["روغن مایع"],
    "steps": [
      "سبزی کوکوی شسته و خشک‌شده را ریز ساطوری کنید تا آب نیندازد.",
      "تخم‌مرغ‌ها را در کاسه‌ای با چنگال بزنید و سبزی، نمک و زردچوبه را اضافه کنید.",
      "تابه نچسب را با روغن روی حرارت متوسط گرم کرده و مایه را داخل آن پهن نمایید.",
      "درب تابه را بگذارید و ۸ دقیقه روی حرارت ملایم بپزید تا زیر آن طلایی شود.",
      "کوکو را برگردانید تا طرف دیگر نیز ۵ دقیقه سرخ شود و همراه ماست سرو کنید."
    ],
    "nutrition": {
      "calories": 280,
      "protein_g": 12.0,
      "fiber_g": 4.0,
      "carbs_g": 6.0,
      "fat_g": 22.0
    }
  },
  {
    "title": "سالاد ماست و مرغ خنک",
    "summary": "شامی سبک، رژیمی و سرشار از پروتئین با ترکیب ماست، مرغ پخته و تخم‌مرغ آب‌پز که سریع آماده می‌شود.",
    "emoji": "🥣",
    "time_minutes": 15,
    "difficulty": "easy",
    "servings": 2,
    "ingredients": [
      {"name": "ماست", "amount": 300.0, "unit": "g", "in_pantry": true},
      {"name": "تخم‌مرغ", "amount": 2.0, "unit": "piece", "in_pantry": true},
      {"name": "خیار", "amount": 2.0, "unit": "piece", "in_pantry": false}
    ],
    "uses": ["ماست", "تخم‌مرغ"],
    "missing": ["خیار"],
    "steps": [
      "تخم‌مرغ‌ها را به مدت ۱۰ دقیقه در آب جوش بپزید تا کاملاً سفت شوند و سپس پوست بگیرید.",
      "خیار شسته‌شده و تخم‌مرغ‌های خنک‌شده را به صورت نگینی خرد کنید.",
      "ماست را در کاسه با نعنا خشک، نمک و فلفل سیاه هم بزنید تا یکدست شود.",
      "مواد خردشده را به سس ماست اضافه کرده و به آرامی مخلوط کنید.",
      "سالاد را ۱۰ دقیقه در یخچال خنک کرده و سپس سرو نمایید."
    ],
    "nutrition": {
      "calories": 210,
      "protein_g": 15.0,
      "fiber_g": 1.0,
      "carbs_g": 10.0,
      "fat_g": 11.0
    }
  }
]"""


def make_mock_gemini_response(
    content_text: str,
    status_code: int = 200,
    prompt_tokens: int = 150,
    completion_tokens: int = 400,
    extra_json: dict | None = None,
    model_id: str = "gemini-3.5-flash-lite",
) -> httpx.Response:
    if extra_json is not None:
        payload = extra_json
    else:
        payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": content_text}],
                        "role": "model",
                    },
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": prompt_tokens,
                "candidatesTokenCount": completion_tokens,
                "totalTokenCount": prompt_tokens + completion_tokens,
            },
        }

    return httpx.Response(
        status_code=status_code,
        json=payload,
        request=httpx.Request(
            "POST",
            f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent",
        ),
    )


def test_clean_json_text():
    raw_markdown = f"```json\n{SAMPLE_VALID_RECIPES_JSON}\n```"
    assert _clean_json_text(raw_markdown) == SAMPLE_VALID_RECIPES_JSON


def test_parse_and_validate_recipes_success():
    recipes = _parse_and_validate_recipes(SAMPLE_VALID_RECIPES_JSON)
    assert len(recipes) == 3
    assert recipes[0].title == "املت سبزیجات و گوجه‌فرنگی"
    assert recipes[0].time_minutes == 15
    assert recipes[0].difficulty == "easy"
    assert recipes[0].servings == 2


def test_parse_and_validate_recipes_invalid_counts():
    with pytest.raises(ValueError, match="Expected 1 to 3 recipes, but received 0 recipes"):
        _parse_and_validate_recipes("[]")

    four_items = [
        {
            "title": f"غذا {i}",
            "summary": "توضیح کامل غذا برای تست",
            "emoji": "🍳",
            "time_minutes": 15,
            "difficulty": "easy",
            "servings": 2,
            "ingredients": [],
            "uses": [],
            "missing": [],
            "steps": ["مرحله ۱"],
            "nutrition": {"calories": 100, "protein_g": 5, "fiber_g": 1, "carbs_g": 5, "fat_g": 5},
        }
        for i in range(4)
    ]
    with pytest.raises(ValueError, match="Expected 1 to 3 recipes, but received 4 recipes"):
        _parse_and_validate_recipes(json.dumps(four_items))


def test_build_user_prompt_prioritizes_expiry():
    today = date.today()
    items = [
        PantryItemInput(name="شیر", quantity=1.0, unit="l", expiry_date=today + timedelta(days=10)),
        PantryItemInput(name="ماست", quantity=500.0, unit="g", expiry_date=today + timedelta(days=1)),
        PantryItemInput(name="برنج", quantity=2.0, unit="kg", expiry_date=None),
        PantryItemInput(name="پنیر", quantity=200.0, unit="g", expiry_date=today),
    ]

    prompt = build_user_prompt(items, meal_type="breakfast", servings=2)
    inventory_section = prompt.split("موجودی انبار و یخچال کاربر")[1]

    pos_panir = inventory_section.index("پنیر")
    pos_mast = inventory_section.index("ماست")
    pos_shir = inventory_section.index("شیر")
    pos_berenj = inventory_section.index("برنج")

    assert pos_panir < pos_mast < pos_shir < pos_berenj


def test_build_user_prompt_flags_expired_items_as_unsafe():
    today = date.today()
    items = [
        PantryItemInput(
            name="شیر فاسد",
            quantity=1.0,
            unit="l",
            expiry_date=today - timedelta(days=2),
        ),
        PantryItemInput(
            name="ماست تازه",
            quantity=500.0,
            unit="g",
            expiry_date=today + timedelta(days=2),
        ),
    ]

    prompt = build_user_prompt(items, meal_type="breakfast", servings=2)

    assert "منقضی شده و غیرقابل مصرف" in prompt
    assert "خطر سلامتی" in prompt
    assert "سالم، اولویت بالا" in prompt
    assert "هرگز از اقلام منقضی‌شده و فاسد استفاده نکنید" in prompt


@pytest.mark.anyio
async def test_gemini_valid_json_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = make_mock_gemini_response(SAMPLE_VALID_RECIPES_JSON)

    config = LLMConfig(
        gemini_api_key="AIzaSyTestFakeKeyDoNotLog",
        gemini_model="gemini-3.5-flash-lite",
        llm_timeout_seconds=10.0,
    )
    service = GeminiLLMService(config=config, client=mock_client)

    items = [
        PantryItemInput(name="تخم‌مرغ", quantity=6.0, unit="piece"),
        PantryItemInput(name="سبزی کوکو", quantity=300.0, unit="g"),
        PantryItemInput(name="ماست", quantity=500.0, unit="g"),
    ]
    recipes = await service.generate_recipes(items, "dinner", 2)

    assert len(recipes) == 3
    assert recipes[0].title == "املت سبزیجات و گوجه‌فرنگی"
    assert mock_client.post.await_count == 1

    # Verify official Gemini REST endpoint, native payload, and header auth (key NOT in URL)
    call_args = mock_client.post.call_args
    called_url = call_args.args[0]
    assert called_url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    assert "AIzaSy" not in called_url
    assert call_args.kwargs["headers"]["x-goog-api-key"] == "AIzaSyTestFakeKeyDoNotLog"
    sent_json = call_args.kwargs["json"]
    assert "system_instruction" in sent_json
    assert sent_json["generationConfig"]["responseMimeType"] == "application/json"
    assert sent_json["generationConfig"]["maxOutputTokens"] == 8192


@pytest.mark.anyio
async def test_gemini_malformed_json_retry_succeeds():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        make_mock_gemini_response("{invalid json...}"),
        make_mock_gemini_response(SAMPLE_VALID_RECIPES_JSON),
    ]

    config = LLMConfig(gemini_api_key="test-gemini-key", llm_timeout_seconds=5.0)
    service = GeminiLLMService(config=config, client=mock_client)

    items = [
        PantryItemInput(name="تخم‌مرغ", quantity=6.0, unit="piece"),
        PantryItemInput(name="سبزی کوکو", quantity=300.0, unit="g"),
        PantryItemInput(name="ماست", quantity=500.0, unit="g"),
    ]
    recipes = await service.generate_recipes(items, "dinner", 2)

    assert len(recipes) == 3
    assert mock_client.post.await_count == 2


@pytest.mark.anyio
async def test_gemini_triggers_retry_on_meal_mismatch_and_false_uses():
    bad_breakfast = """[
      {
        "title": "زرشک‌پلو با مرغ",
        "summary": "غذای کامل ناهار با برنج زعفرانی و مرغ برای وعده اصلی.",
        "emoji": "🍗",
        "time_minutes": 50,
        "difficulty": "medium",
        "servings": 2,
        "ingredients": [
          {"name": "سینه مرغ", "amount": 300.0, "unit": "g", "in_pantry": true},
          {"name": "برنج", "amount": 200.0, "unit": "g", "in_pantry": true}
        ],
        "uses": ["سینه مرغ", "برنج"],
        "missing": [],
        "steps": ["مرحله ۱", "مرحله ۲", "مرحله ۳", "مرحله ۴", "مرحله ۵"],
        "nutrition": {"calories": 550, "protein_g": 35, "fiber_g": 2, "carbs_g": 60, "fat_g": 15}
      }
    ]"""

    valid_breakfast = """[
      {
        "title": "املت گوجه‌فرنگی قهوه‌خانه‌ای",
        "summary": "صبحانه‌ای دلچسب و گرم با تخم‌مرغ تازه و گوجه‌فرنگی رنده‌شده برای شروع روز.",
        "emoji": "🍳",
        "time_minutes": 15,
        "difficulty": "easy",
        "servings": 2,
        "ingredients": [
          {"name": "تخم‌مرغ", "amount": 3.0, "unit": "piece", "in_pantry": false},
          {"name": "گوجه‌فرنگی", "amount": 2.0, "unit": "piece", "in_pantry": false}
        ],
        "uses": [],
        "missing": ["تخم‌مرغ", "گوجه‌فرنگی"],
        "steps": [
          "گوجه‌ها را بشویید و به صورت رنده‌شده آماده کنید.",
          "گوجه‌ها را ۵ دقیقه در تابه بدون روغن تفت دهید تا آبشان بخار شود.",
          "روغن و ادویه اضافه کرده و ۳ دقیقه دیگر تفت دهید.",
          "تخم‌مرغ‌ها را روی سس بشکنید و به آرامی مخلوط کنید.",
          "با نان تازه بلافاصله سرو نمایید."
        ],
        "nutrition": {"calories": 230, "protein_g": 14, "fiber_g": 2, "carbs_g": 7, "fat_g": 15}
      }
    ]"""

    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        make_mock_gemini_response(bad_breakfast),
        make_mock_gemini_response(valid_breakfast),
    ]

    config = LLMConfig(gemini_api_key="test-gemini-key", llm_timeout_seconds=5.0)
    service = GeminiLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece")]
    recipes = await service.generate_recipes(items, "breakfast", 2)

    assert mock_client.post.await_count == 2
    assert len(recipes) == 1
    assert recipes[0].title == "املت گوجه‌فرنگی قهوه‌خانه‌ای"
    assert recipes[0].uses == ["تخم‌مرغ"]
    assert recipes[0].missing == ["گوجه‌فرنگی"]


@pytest.mark.anyio
async def test_gemini_returns_fewer_than_three_when_partial_valid():
    mixed_response = """[
      {
        "title": "املت گوجه‌فرنگی قهوه‌خانه‌ای",
        "summary": "صبحانه‌ای گرم و سرشار از پروتئین با تخم‌مرغ تازه و گوجه‌فرنگی پخته.",
        "emoji": "🍳",
        "time_minutes": 15,
        "difficulty": "easy",
        "servings": 2,
        "ingredients": [
          {"name": "تخم‌مرغ", "amount": 2.0, "unit": "piece", "in_pantry": true},
          {"name": "گوجه‌فرنگی", "amount": 2.0, "unit": "piece", "in_pantry": false}
        ],
        "uses": ["تخم‌مرغ"],
        "missing": ["گوجه‌فرنگی"],
        "steps": [
          "گوجه‌ها را نگینی ریز خرد کرده و آماده کنید.",
          "در تابه ۵ دقیقه با حرارت متوسط تفت دهید.",
          "روغن و نمک را اضافه کرده و هم بزنید.",
          "تخم‌مرغ‌ها را بشکنید و با حرارت ملایم بپزید.",
          "گرم همراه نان تازه سرو کنید."
        ],
        "nutrition": {"calories": 230, "protein_g": 14, "fiber_g": 2, "carbs_g": 7, "fat_g": 15}
      },
      {
        "title": "عدسی ساده بدون تخم‌مرغ",
        "summary": "صبحانه گرم با عدس و سیب‌زمینی که بسیار مقوی است.",
        "emoji": "🍲",
        "time_minutes": 35,
        "difficulty": "easy",
        "servings": 2,
        "ingredients": [
          {"name": "عدس", "amount": 100.0, "unit": "g", "in_pantry": false},
          {"name": "پیاز", "amount": 1.0, "unit": "piece", "in_pantry": false}
        ],
        "uses": [],
        "missing": ["عدس", "پیاز"],
        "steps": [
          "عدس را بشویید و بپزید.",
          "پیاز را سرخ کنید.",
          "با عدس مخلوط کنید.",
          "چند دقیقه جا بیفتد.",
          "سرو کنید."
        ],
        "nutrition": {"calories": 280, "protein_g": 15, "fiber_g": 8, "carbs_g": 40, "fat_g": 6}
      }
    ]"""

    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        make_mock_gemini_response(mixed_response),
        make_mock_gemini_response(mixed_response),
    ]

    config = LLMConfig(gemini_api_key="test-gemini-key", llm_timeout_seconds=5.0)
    service = GeminiLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece")]
    recipes = await service.generate_recipes(items, "breakfast", 2)

    assert len(recipes) == 1
    assert recipes[0].title == "املت گوجه‌فرنگی قهوه‌خانه‌ای"


@pytest.mark.anyio
async def test_gemini_two_failures_raises_llm_invalid_response():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        make_mock_gemini_response("Not JSON at all"),
        make_mock_gemini_response("Still not JSON"),
    ]

    config = LLMConfig(gemini_api_key="test-gemini-key", llm_timeout_seconds=5.0)
    service = GeminiLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="ماست", quantity=500.0, unit="g")]
    with pytest.raises(LLMInvalidResponse, match="invalid response after retry"):
        await service.generate_recipes(items, "snack", 1)

    assert mock_client.post.await_count == 2


@pytest.mark.anyio
async def test_gemini_timeout_raises_llm_timeout():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = httpx.ReadTimeout("Connection timed out")

    config = LLMConfig(gemini_api_key="test-gemini-key", llm_timeout_seconds=2.0)
    service = GeminiLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="شیر", quantity=1.0, unit="l")]
    with pytest.raises(LLMTimeout, match="timed out"):
        await service.generate_recipes(items, "breakfast", 2)


@pytest.mark.anyio
async def test_gemini_400_raises_invalid_request_error():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        status_code=400,
        json={"error": {"code": 400, "message": "Invalid argument"}},
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"),
    )

    service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key"), client=mock_client)
    with pytest.raises(LLMInvalidRequestError):
        await service.generate_recipes([PantryItemInput(name="نان", quantity=1.0, unit="piece")], "breakfast", 1)


@pytest.mark.anyio
async def test_gemini_auth_errors_raise_llm_auth_error():
    for code in (401, 403):
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.post.return_value = httpx.Response(
            status_code=code,
            json={"error": {"code": code, "message": "API key invalid"}},
            request=httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"),
        )

        service = GeminiLLMService(config=LLMConfig(gemini_api_key="invalid-key"), client=mock_client)
        with pytest.raises(LLMAuthenticationError):
            await service.generate_recipes([PantryItemInput(name="نان", quantity=1.0, unit="piece")], "breakfast", 1)


@pytest.mark.anyio
async def test_gemini_404_raises_model_not_found_error():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        status_code=404,
        json={"error": {"code": 404, "message": "Model not found"}},
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/unknown:generateContent"),
    )

    service = GeminiLLMService(
        config=LLMConfig(gemini_api_key="test-key", gemini_model="unknown"),
        client=mock_client,
    )
    with pytest.raises(LLMModelNotFoundError):
        await service.generate_recipes([PantryItemInput(name="نان", quantity=1.0, unit="piece")], "breakfast", 1)


@pytest.mark.anyio
async def test_gemini_rate_limit_raises_llm_rate_limit_error():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        status_code=429,
        json={"error": {"code": 429, "message": "Resource exhausted"}},
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"),
    )

    service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key"), client=mock_client)
    with pytest.raises(LLMRateLimitError):
        await service.generate_recipes([PantryItemInput(name="نان", quantity=1.0, unit="piece")], "breakfast", 1)


@pytest.mark.anyio
async def test_gemini_500_503_raise_provider_error():
    for code in (500, 503):
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.post.return_value = httpx.Response(
            status_code=code,
            text="Service Unavailable",
            request=httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"),
        )

        service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key"), client=mock_client)
        with pytest.raises(LLMProviderError):
            await service.generate_recipes([PantryItemInput(name="نان", quantity=1.0, unit="piece")], "breakfast", 1)


@pytest.mark.anyio
async def test_gemini_empty_or_blocked_candidates_raise_invalid_response():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = make_mock_gemini_response("", extra_json={"candidates": []})

    service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key"), client=mock_client)
    with pytest.raises(LLMInvalidResponse, match="missing or empty candidates"):
        await service.generate_recipes([PantryItemInput(name="نان", quantity=1.0, unit="piece")], "breakfast", 1)

    mock_client.post.return_value = make_mock_gemini_response(
        "",
        extra_json={"promptFeedback": {"blockReason": "SAFETY"}},
    )
    with pytest.raises(LLMInvalidResponse, match="blocked"):
        await service.generate_recipes([PantryItemInput(name="نان", quantity=1.0, unit="piece")], "breakfast", 1)


@pytest.mark.anyio
async def test_gemini_max_tokens_triggers_retry_and_never_accepts_truncated_json():
    # Even if a partial JSON happens to look parseable, finishReason == "MAX_TOKENS" MUST trigger retry / fail
    truncated_payload = {
        "candidates": [
            {
                "content": {"parts": [{"text": SAMPLE_VALID_RECIPES_JSON[:120]}], "role": "model"},
                "finishReason": "MAX_TOKENS",
            }
        ],
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 8192},
    }
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        make_mock_gemini_response("", extra_json=truncated_payload),
        make_mock_gemini_response("", extra_json=truncated_payload),
    ]

    service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key"), client=mock_client)
    with pytest.raises(LLMInvalidResponse, match="MAX_TOKENS"):
        await service.generate_recipes(
            [PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece")],
            "breakfast",
            2,
        )
    assert mock_client.post.await_count == 2


@pytest.mark.anyio
async def test_gemini_timeout_resets_internal_http_client():
    service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key", llm_timeout_seconds=0.05))
    first_client = service._get_client()

    async def slow_post(*args, **kwargs):
        raise httpx.ReadTimeout("Timed out")

    with patch.object(first_client, "post", side_effect=slow_post):
        with pytest.raises(LLMTimeout):
            await service.generate_recipes(
                [PantryItemInput(name="تخم‌مرغ", quantity=2.0, unit="piece")],
                "breakfast",
                1,
            )

    # Internal client must have been closed and cleared after timeout to avoid reuse of broken connections
    assert first_client.is_closed
    assert service._client is None
    new_client = service._get_client()
    assert new_client is not first_client
    await service.close()


@pytest.mark.anyio
async def test_gemini_telemetry_logging_and_free_vs_paid_tier_pricing(monkeypatch):
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = make_mock_gemini_response(
        SAMPLE_VALID_RECIPES_JSON, prompt_tokens=200, completion_tokens=500
    )

    config = LLMConfig(
        gemini_api_key="test-key",
        gemini_model="gemini-3.5-flash-lite",
        llm_timeout_seconds=10.0,
    )
    service = GeminiLLMService(config=config, client=mock_client)

    with patch("app.llm.gemini_client.log_llm_telemetry") as mock_telemetry:
        items = [
            PantryItemInput(name="تخم‌مرغ", quantity=6.0, unit="piece"),
            PantryItemInput(name="سبزی کوکو", quantity=300.0, unit="g"),
            PantryItemInput(name="ماست", quantity=500.0, unit="g"),
        ]
        await service.generate_recipes(items, "dinner", 2, user_id=42, request_id="req-123")

        assert mock_telemetry.called
        call_kwargs = mock_telemetry.call_args.kwargs
        assert call_kwargs["user_id"] == 42
        assert call_kwargs["request_id"] == "req-123"
        assert call_kwargs["model_name"] == "gemini-3.5-flash-lite"
        assert call_kwargs["input_tokens"] == 200
        assert call_kwargs["output_tokens"] == 500
        assert call_kwargs["status"] == "success"

    # Verify Free Tier computes $0.00 whereas Paid Tier uses $0.30/$2.50 per 1M
    monkeypatch.setenv("LLM_BILLING_TIER", "free")
    free_data = log_llm_telemetry(
        user_id=1, request_id="r1", model_name="gemini-3.5-flash-lite",
        input_tokens=1_000_000, output_tokens=1_000_000, latency_ms=100.0, status="success",
    )
    assert free_data["estimated_cost_usd"] == 0.0

    monkeypatch.setenv("LLM_BILLING_TIER", "paid")
    paid_data = log_llm_telemetry(
        user_id=1, request_id="r2", model_name="gemini-3.5-flash-lite",
        input_tokens=1_000_000, output_tokens=1_000_000, latency_ms=100.0, status="success",
    )
    assert paid_data["estimated_cost_usd"] == 2.8


@pytest.mark.anyio
async def test_gemini_transient_connect_error_retries_once_and_recovers():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        httpx.ConnectError("Transient socket reset"),
        make_mock_gemini_response(SAMPLE_VALID_RECIPES_JSON),
    ]

    service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key"), client=mock_client)
    items = [
        PantryItemInput(name="تخم‌مرغ", quantity=6.0, unit="piece"),
        PantryItemInput(name="سبزی کوکو", quantity=300.0, unit="g"),
        PantryItemInput(name="ماست", quantity=500.0, unit="g"),
    ]
    recipes = await service.generate_recipes(items, "dinner", 2)
    assert len(recipes) == 3
    assert mock_client.post.await_count == 2


@pytest.mark.anyio
async def test_gemini_403_location_block_maps_to_provider_error():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        status_code=403,
        json={
            "error": {
                "code": 403,
                "status": "FAILED_PRECONDITION",
                "message": "User location is not supported for the API use.",
            }
        },
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"),
    )

    service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key"), client=mock_client)
    with pytest.raises(LLMProviderError, match="VPN"):
        await service.generate_recipes([PantryItemInput(name="نان", quantity=1.0, unit="piece")], "breakfast", 1)


@pytest.mark.anyio
async def test_gemini_exclude_titles_triggers_retry_when_repeated_and_prefers_fresh():
    repeated_resp = """[
      {
        "title": "املت گوجه‌فرنگی قهوه‌خانه‌ای",
        "summary": "صبحانه گرم با تخم‌مرغ تازه و گوجه‌فرنگی پخته.",
        "emoji": "🍳",
        "time_minutes": 15,
        "difficulty": "easy",
        "servings": 2,
        "ingredients": [
          {"name": "تخم‌مرغ", "amount": 2.0, "unit": "piece", "in_pantry": true},
          {"name": "گوجه‌فرنگی", "amount": 2.0, "unit": "piece", "in_pantry": false}
        ],
        "uses": ["تخم‌مرغ"],
        "missing": ["گوجه‌فرنگی"],
        "steps": [
          "گوجه‌ها را نگینی ریز خرد کنید.",
          "در تابه ۵ دقیقه روی حرارت متوسط تفت دهید.",
          "روغن و نمک و فلفل اضافه کنید.",
          "تخم‌مرغ‌ها را بشکنید و با حرارت ملایم بپزید.",
          "با نان تازه سرو کنید."
        ],
        "nutrition": {"calories": 230, "protein_g": 14, "fiber_g": 2, "carbs_g": 7, "fat_g": 15}
      }
    ]"""
    fresh_resp = """[
      {
        "title": "نرگسی اسفناج و تخم‌مرغ",
        "summary": "صبحانه سنتی مقوی با اسفناج و تخم‌مرغ تازه.",
        "emoji": "🥬",
        "time_minutes": 20,
        "difficulty": "easy",
        "servings": 2,
        "ingredients": [
          {"name": "تخم‌مرغ", "amount": 2.0, "unit": "piece", "in_pantry": true},
          {"name": "اسفناج", "amount": 150.0, "unit": "g", "in_pantry": false}
        ],
        "uses": ["تخم‌مرغ"],
        "missing": ["اسفناج"],
        "steps": [
          "اسفناج را بشویید و خرد کنید.",
          "در تابه روی حرارت ملایم ۴ دقیقه تفت دهید.",
          "کمی روغن و زردچوبه اضافه کنید.",
          "تخم‌مرغ‌ها را بشکنید و ۳ دقیقه بپزید.",
          "گرم همراه نان تازه سرو کنید."
        ],
        "nutrition": {"calories": 240, "protein_g": 15, "fiber_g": 3.5, "carbs_g": 8, "fat_g": 16}
      }
    ]"""

    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        make_mock_gemini_response(repeated_resp),
        make_mock_gemini_response(fresh_resp),
    ]

    service = GeminiLLMService(config=LLMConfig(gemini_api_key="test-key"), client=mock_client)
    recipes = await service.generate_recipes(
        [PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece")],
        "breakfast",
        2,
        exclude_titles=["املت گوجه‌فرنگی قهوه‌خانه‌ای"],
    )

    assert mock_client.post.await_count == 2
    assert len(recipes) == 1
    assert recipes[0].title == "نرگسی اسفناج و تخم‌مرغ"
    first_prompt = mock_client.post.call_args_list[0].kwargs["json"]["contents"][0]["parts"][0]["text"]
    assert "املت گوجه‌فرنگی قهوه‌خانه‌ای" in first_prompt
