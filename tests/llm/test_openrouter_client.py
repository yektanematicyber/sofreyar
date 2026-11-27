from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.llm.config import LLMConfig
from app.llm.interface import (
    LLMAuthenticationError,
    LLMInvalidResponse,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeout,
    PantryItemInput,
)
from app.llm.openrouter_client import (
    OpenRouterLLMService,
    _clean_json_text,
    _parse_and_validate_recipes,
)
from app.llm.prompts import build_user_prompt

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


def make_mock_openrouter_response(
    content_text: str,
    status_code: int = 200,
    prompt_tokens: int = 150,
    completion_tokens: int = 400,
    extra_json: dict | None = None,
) -> httpx.Response:
    if extra_json is not None:
        payload = extra_json
    else:
        payload = {
            "id": "gen-test-12345",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": content_text,
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }

    return httpx.Response(
        status_code=status_code,
        json=payload,
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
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

    four_items = (
        [{"title": f"غذا {i}", "summary": "توضیح کامل غذا برای تست", "emoji": "🍳", "time_minutes": 15,
          "difficulty": "easy", "servings": 2, "ingredients": [], "uses": [], "missing": [],
          "steps": ["مرحله ۱"], "nutrition": {"calories": 100, "protein_g": 5, "fiber_g": 1, "carbs_g": 5, "fat_g": 5}}
         for i in range(4)]
    )
    import json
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
async def test_openrouter_valid_json_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = make_mock_openrouter_response(SAMPLE_VALID_RECIPES_JSON)

    config = LLMConfig(
        llm_api_key="sk-or-v1-test",
        llm_model="google/gemma-4-26b-a4b-it:free",
        llm_timeout_seconds=5.0,
    )
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [
        PantryItemInput(name="تخم‌مرغ", quantity=6.0, unit="piece"),
        PantryItemInput(name="سبزی کوکو", quantity=300.0, unit="g"),
        PantryItemInput(name="ماست", quantity=500.0, unit="g"),
    ]
    recipes = await service.generate_recipes(items, "dinner", 2)

    assert len(recipes) == 3
    assert recipes[0].title == "املت سبزیجات و گوجه‌فرنگی"
    assert mock_client.post.await_count == 1


@pytest.mark.anyio
async def test_openrouter_malformed_json_retry_succeeds():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        make_mock_openrouter_response("{invalid json...}"),
        make_mock_openrouter_response(SAMPLE_VALID_RECIPES_JSON),
    ]

    config = LLMConfig(llm_api_key="sk-or-v1-test", llm_timeout_seconds=5.0)
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [
        PantryItemInput(name="تخم‌مرغ", quantity=6.0, unit="piece"),
        PantryItemInput(name="سبزی کوکو", quantity=300.0, unit="g"),
        PantryItemInput(name="ماست", quantity=500.0, unit="g"),
    ]
    recipes = await service.generate_recipes(items, "dinner", 2)

    assert len(recipes) == 3
    assert mock_client.post.await_count == 2


@pytest.mark.anyio
async def test_openrouter_triggers_retry_on_meal_mismatch_and_false_uses():
    # Attempt 1 returns زرشک پلو با مرغ for breakfast with false uses!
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
        make_mock_openrouter_response(bad_breakfast),
        make_mock_openrouter_response(valid_breakfast),
    ]

    config = LLMConfig(llm_api_key="sk-or-v1-test", llm_timeout_seconds=5.0)
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece")]
    recipes = await service.generate_recipes(items, "breakfast", 2)

    assert mock_client.post.await_count == 2
    assert len(recipes) == 1
    # Validator fixed LLM's missing/false in_pantry flags cleanly
    assert recipes[0].title == "املت گوجه‌فرنگی قهوه‌خانه‌ای"
    assert recipes[0].uses == ["تخم‌مرغ"]
    assert recipes[0].missing == ["گوجه‌فرنگی"]


@pytest.mark.anyio
async def test_openrouter_returns_fewer_than_three_when_partial_valid():
    # LLM returns 2 recipes where only 1 uses pantry item and matches breakfast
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
    # Even after retry, returns mixed_response -> returns ONLY the 1 valid recipe without inventing fillers
    mock_client.post.side_effect = [
        make_mock_openrouter_response(mixed_response),
        make_mock_openrouter_response(mixed_response),
    ]

    config = LLMConfig(llm_api_key="sk-or-v1-test", llm_timeout_seconds=5.0)
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece")]
    recipes = await service.generate_recipes(items, "breakfast", 2)

    assert len(recipes) == 1
    assert recipes[0].title == "املت گوجه‌فرنگی قهوه‌خانه‌ای"


@pytest.mark.anyio
async def test_openrouter_two_failures_raises_llm_invalid_response():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = [
        make_mock_openrouter_response("Not JSON at all"),
        make_mock_openrouter_response("Still not JSON"),
    ]

    config = LLMConfig(llm_api_key="sk-or-v1-test", llm_timeout_seconds=5.0)
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="ماست", quantity=500.0, unit="g")]
    with pytest.raises(LLMInvalidResponse, match="invalid response after retry"):
        await service.generate_recipes(items, "snack", 1)

    assert mock_client.post.await_count == 2


@pytest.mark.anyio
async def test_openrouter_timeout_raises_llm_timeout():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = httpx.ReadTimeout("Connection timed out")

    config = LLMConfig(llm_api_key="sk-or-v1-test", llm_timeout_seconds=2.0)
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="شیر", quantity=1.0, unit="l")]
    with pytest.raises(LLMTimeout, match="timed out"):
        await service.generate_recipes(items, "breakfast", 2)


@pytest.mark.anyio
async def test_openrouter_auth_error_raises_llm_auth_error():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        status_code=401,
        text='{"error": "Unauthorized"}',
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
    )

    config = LLMConfig(llm_api_key="invalid-key")
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="نان", quantity=1.0, unit="piece")]
    with pytest.raises(LLMAuthenticationError):
        await service.generate_recipes(items, "breakfast", 1)


@pytest.mark.anyio
async def test_openrouter_rate_limit_raises_llm_rate_limit_error():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        status_code=429,
        text='{"error": "Rate limit exceeded"}',
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
    )

    config = LLMConfig(llm_api_key="test-key")
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="نان", quantity=1.0, unit="piece")]
    with pytest.raises(LLMRateLimitError):
        await service.generate_recipes(items, "breakfast", 1)


@pytest.mark.anyio
async def test_openrouter_provider_error_payload_handling():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        status_code=500,
        text="Internal Server Error",
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
    )

    config = LLMConfig(llm_api_key="test-key")
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="نان", quantity=1.0, unit="piece")]
    with pytest.raises(LLMProviderError):
        await service.generate_recipes(items, "breakfast", 1)


@pytest.mark.anyio
async def test_openrouter_empty_choices_raises_invalid_response():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = make_mock_openrouter_response("", extra_json={"id": "test", "choices": []})

    config = LLMConfig(llm_api_key="test-key")
    service = OpenRouterLLMService(config=config, client=mock_client)

    items = [PantryItemInput(name="نان", quantity=1.0, unit="piece")]
    with pytest.raises(LLMInvalidResponse, match="missing or empty choices"):
        await service.generate_recipes(items, "breakfast", 1)


@pytest.mark.anyio
async def test_openrouter_telemetry_logging():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = make_mock_openrouter_response(
        SAMPLE_VALID_RECIPES_JSON, prompt_tokens=200, completion_tokens=500
    )

    config = LLMConfig(
        llm_api_key="test-key",
        llm_model="google/gemma-4-26b-a4b-it:free",
        llm_timeout_seconds=10.0,
    )
    service = OpenRouterLLMService(config=config, client=mock_client)

    with patch("app.llm.openrouter_client.log_llm_telemetry") as mock_telemetry:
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
        assert call_kwargs["model_name"] == "google/gemma-4-26b-a4b-it:free"
        assert call_kwargs["input_tokens"] == 200
        assert call_kwargs["output_tokens"] == 500
        assert call_kwargs["status"] == "success"
