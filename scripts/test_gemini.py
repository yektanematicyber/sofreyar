#!/usr/bin/env python3
"""Manual standalone script to verify live Google AI Studio (Gemini API) connectivity."""

import asyncio
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
BASE_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
URL = f"{BASE_URL}/models/{MODEL}:generateContent"


async def test_gemini() -> None:
    if not API_KEY or API_KEY.startswith("your_"):
        print("ERROR: GEMINI_API_KEY is not configured in .env!")
        return

    headers = {
        "x-goog-api-key": API_KEY,
        "Content-Type": "application/json",
    }

    payload = {
        "system_instruction": {
            "parts": [
                {
                    "text": "شما «سفره‌یار» هستید؛ دستیار هوشمند آشپزی ایرانی. همیشه به فارسی روان و دقیق پاسخ دهید."
                }
            ]
        },
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": "سلام! با سینه مرغ و سیب‌زمینی چه غذایی پیشنهاد می‌کنی؟ کوتاه و کاربردی بگو."
                    }
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": 600,
        },
    }

    print(f"Sending test request to Google AI Studio Gemini API (model: {MODEL})...")

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(URL, headers=headers, json=payload)

            print("\nHTTP Status:", response.status_code)

            if response.status_code == 200:
                data = response.json()
                candidates = data.get("candidates", [])
                if not candidates:
                    print("ERROR: Gemini returned no candidates.")
                    return
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                print("\nAI Response:")
                print(text)
                print("\nUsage:", data.get("usageMetadata"))
            elif response.status_code == 400:
                print("API Error (400 Bad Request): Invalid payload or parameter.")
            elif response.status_code in (401, 403):
                print("API Error (401/403 Unauthorized): Invalid GEMINI_API_KEY or permission denied.")
            elif response.status_code == 404:
                print(f"API Error (404 Not Found): Model '{MODEL}' not found.")
            elif response.status_code == 429:
                print("API Error (429 Rate Limit): Quota or rate limit exceeded.")
            else:
                print(f"API Error ({response.status_code}): Temporary provider failure.")
    except httpx.TimeoutException:
        print("ERROR: Request timed out.")
    except httpx.RequestError as error:
        print("Network Error:", type(error).__name__)


if __name__ == "__main__":
    asyncio.run(test_gemini())
