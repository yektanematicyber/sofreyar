import asyncio
import json
import logging
import time
from typing import Any

import httpx
from pydantic import ValidationError

from app.llm.config import LLMConfig, get_llm_config
from app.llm.interface import (
    LLMAuthenticationError,
    LLMInvalidRequestError,
    LLMInvalidResponse,
    LLMModelNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMService,
    LLMTimeout,
    MealType,
    PantryItemInput,
    Recipe,
)
from app.llm.prompts import SYSTEM_PROMPT, build_retry_prompt, build_user_prompt
from app.llm.telemetry import log_llm_telemetry
from app.llm.validator import normalize_persian_text, validate_and_normalize_recipes

logger = logging.getLogger("safreyar.llm.gemini")


def _clean_json_text(raw_text: str) -> str:
    """Strips possible markdown code fence blocks from the raw model response."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _parse_and_validate_recipes(raw_text: str) -> list[Recipe]:
    """Parses JSON text and validates schema for 1 to 3 recipes."""
    cleaned = _clean_json_text(raw_text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as err:
        raise ValueError(f"Malformed JSON: {err}") from err

    # Support list or dict wrapped format {"recipes": [...]}
    if isinstance(data, dict):
        if "recipes" in data and isinstance(data["recipes"], list):
            data = data["recipes"]
        else:
            raise ValueError("Expected a JSON array of recipes or {'recipes': [...]}")

    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON list, got {type(data).__name__}")

    if not (1 <= len(data) <= 3):
        raise ValueError(
            f"Expected 1 to 3 recipes, but received {len(data)} recipes."
        )

    recipes: list[Recipe] = []
    for idx, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Recipe #{idx} is not a valid JSON object.")
        try:
            recipes.append(Recipe.model_validate(item))
        except ValidationError as err:
            raise ValueError(f"Validation error in recipe #{idx}: {err}") from err

    return recipes


def _scrub_secret(text: str, api_key: str) -> str:
    """Removes API key substrings from diagnostic messages before logging."""
    cleaned = text.strip()
    if api_key and api_key.strip():
        cleaned = cleaned.replace(api_key.strip(), "[REDACTED]")
    return cleaned[:200]


def _extract_safe_error_detail(response: httpx.Response, api_key: str) -> tuple[str, str]:
    """Extracts sanitized (google_status, google_message) from a Gemini HTTP error response."""
    try:
        body = response.json()
        err_obj = body.get("error") if isinstance(body, dict) else None
        if isinstance(err_obj, dict):
            g_status = str(err_obj.get("status") or "")
            g_msg = str(err_obj.get("message") or "")
            return _scrub_secret(g_status, api_key), _scrub_secret(g_msg, api_key)
    except Exception:
        pass
    return "", ""


class _GeminiTruncatedResponse(ValueError):
    """Internal signal when Gemini stops with finishReason == MAX_TOKENS."""


def _is_excluded_title(title: str, excluded_norms: set[str]) -> bool:
    norm = normalize_persian_text(title)
    return bool(norm and norm in excluded_norms)


def _select_fresh_recipes(
    primary: list[Recipe],
    secondary: list[Recipe],
    excluded_norms: set[str],
    limit: int = 3,
) -> list[Recipe]:
    """Prefers non-excluded, deduplicated recipes across retry attempts before falling back."""
    chosen: list[Recipe] = []
    seen_titles: set[str] = set()

    for pool in (primary, secondary):
        for recipe in pool:
            norm = normalize_persian_text(recipe.title)
            if norm in seen_titles or (excluded_norms and norm in excluded_norms):
                continue
            seen_titles.add(norm)
            chosen.append(recipe)
            if len(chosen) >= limit:
                return chosen

    if chosen:
        return chosen

    for pool in (primary, secondary):
        for recipe in pool:
            norm = normalize_persian_text(recipe.title)
            if norm in seen_titles:
                continue
            seen_titles.add(norm)
            chosen.append(recipe)
            if len(chosen) >= limit:
                return chosen
    return chosen


class GeminiLLMService(LLMService):
    """Production LLM Service using Google AI Studio's official Gemini REST API."""

    def __init__(
        self,
        config: LLMConfig | None = None,
        client: httpx.AsyncClient | None = None,
    ):
        self.config = config or get_llm_config()
        self._custom_client = client is not None
        self._client: httpx.AsyncClient | None = client or self._create_client()

    def _create_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self.config.llm_timeout_seconds, connect=10.0),
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
        )

    def _get_client(self) -> httpx.AsyncClient:
        if self._custom_client and self._client is not None:
            return self._client
        if self._client is None or self._client.is_closed:
            self._client = self._create_client()
        return self._client

    async def _reset_internal_client(self) -> None:
        """Closes and clears the internal HTTP client after timeout or transport failure."""
        if not self._custom_client and self._client is not None:
            old_client = self._client
            self._client = None
            if not old_client.is_closed:
                try:
                    await old_client.aclose()
                except Exception:
                    pass

    async def close(self) -> None:
        """Closes the underlying httpx.AsyncClient if managed internally."""
        if not self._custom_client and self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "GeminiLLMService":
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close()

    async def _call_model(
        self,
        prompt: str,
        attempt: int,
        user_id: int | None = None,
        request_id: str | None = None,
    ) -> tuple[str, int, int, float, str]:
        """Calls Gemini generateContent REST API with bounded timeout, MAX_TOKENS detection, and error categorization."""
        if not self.config.gemini_api_key or not self.config.gemini_api_key.strip():
            logger.error("Gemini API key is missing")
            log_llm_telemetry(
                user_id=user_id,
                request_id=request_id,
                model_name=self.config.gemini_model,
                input_tokens=0,
                output_tokens=0,
                latency_ms=0.0,
                status="provider_error",
            )
            raise LLMAuthenticationError("Gemini API key is not configured.")

        base_url = self.config.gemini_base_url.rstrip("/")
        model_id = self.config.gemini_model.strip()
        url = f"{base_url}/models/{model_id}:generateContent"

        headers = {
            "x-goog-api-key": self.config.gemini_api_key.strip(),
            "Content-Type": "application/json",
        }

        payload = {
            "system_instruction": {
                "parts": [{"text": SYSTEM_PROMPT}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "temperature": 0.7,
                "maxOutputTokens": 8192,
                "responseMimeType": "application/json",
            },
        }

        response: httpx.Response | None = None
        start_time = time.monotonic()
        for transport_attempt in range(2):
            client = self._get_client()
            try:
                response = await asyncio.wait_for(
                    client.post(
                        url,
                        headers=headers,
                        json=payload,
                    ),
                    timeout=self.config.llm_timeout_seconds,
                )
                break
            except (httpx.TimeoutException, asyncio.TimeoutError) as err:
                latency_ms = round((time.monotonic() - start_time) * 1000, 2)
                await self._reset_internal_client()
                logger.warning(
                    "Gemini request timed out | model=%s attempt=%d timeout_s=%.1f",
                    model_id,
                    attempt,
                    self.config.llm_timeout_seconds,
                )
                log_llm_telemetry(
                    user_id=user_id,
                    request_id=request_id,
                    model_name=model_id,
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=latency_ms,
                    status="timeout",
                )
                raise LLMTimeout(
                    f"Gemini request timed out after {self.config.llm_timeout_seconds} seconds"
                ) from err
            except httpx.RequestError as err:
                await self._reset_internal_client()
                safe_err = _scrub_secret(str(err), self.config.gemini_api_key)
                if transport_attempt == 0 and isinstance(err, httpx.ConnectError):
                    logger.warning(
                        "Gemini transient ConnectError (%s); resetting HTTP client and retrying once.",
                        safe_err or type(err).__name__,
                    )
                    await asyncio.sleep(0.4)
                    continue
                latency_ms = round((time.monotonic() - start_time) * 1000, 2)
                logger.error(
                    "Gemini network connection error: %s | detail=%s",
                    type(err).__name__,
                    safe_err or "unavailable",
                )
                log_llm_telemetry(
                    user_id=user_id,
                    request_id=request_id,
                    model_name=model_id,
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=latency_ms,
                    status="provider_error",
                )
                raise LLMProviderError("Gemini network connection failed.") from err

        assert response is not None
        latency_ms = round((time.monotonic() - start_time) * 1000, 2)

        # Categorize HTTP status codes safely without leaking API keys or internal provider payloads
        g_status, g_msg = ("", "")
        if response.is_error:
            g_status, g_msg = _extract_safe_error_detail(response, self.config.gemini_api_key)

        if response.status_code == 400:
            logger.error(
                "Gemini rejected request payload (status 400) | model=%s status=%s reason=%s",
                model_id,
                g_status or "BAD_REQUEST",
                g_msg or "invalid payload",
            )
            log_llm_telemetry(
                user_id=user_id,
                request_id=request_id,
                model_name=model_id,
                input_tokens=0,
                output_tokens=0,
                latency_ms=latency_ms,
                status="provider_error",
            )
            raise LLMInvalidRequestError("Gemini rejected the request format (HTTP 400).")
        elif response.status_code in (401, 403):
            logger.error(
                "Gemini authentication/permission error (status %d) | status=%s reason=%s",
                response.status_code,
                g_status or "UNKNOWN",
                g_msg or "forbidden",
            )
            log_llm_telemetry(
                user_id=user_id,
                request_id=request_id,
                model_name=model_id,
                input_tokens=0,
                output_tokens=0,
                latency_ms=latency_ms,
                status="provider_error",
            )
            lower_msg = g_msg.lower()
            if response.status_code == 403 and (
                "location is not supported" in lower_msg
                or "user location" in lower_msg
                or "not available in your country" in lower_msg
            ):
                raise LLMProviderError(
                    "Gemini API blocked the current IP/location (check VPN connection)."
                )
            raise LLMAuthenticationError(
                f"Gemini authentication failed with status {response.status_code}."
            )
        elif response.status_code == 404:
            logger.error("Gemini model not found (status 404) | model=%s", model_id)
            log_llm_telemetry(
                user_id=user_id,
                request_id=request_id,
                model_name=model_id,
                input_tokens=0,
                output_tokens=0,
                latency_ms=latency_ms,
                status="provider_error",
            )
            raise LLMModelNotFoundError(f"Gemini model '{model_id}' was not found.")
        elif response.status_code == 429:
            logger.warning("Gemini rate limit or quota reached (status 429) | model=%s", model_id)
            log_llm_telemetry(
                user_id=user_id,
                request_id=request_id,
                model_name=model_id,
                input_tokens=0,
                output_tokens=0,
                latency_ms=latency_ms,
                status="provider_error",
            )
            raise LLMRateLimitError("Gemini API rate limit or quota exceeded.")
        elif response.is_error:
            logger.error("Gemini returned HTTP %d | model=%s", response.status_code, model_id)
            log_llm_telemetry(
                user_id=user_id,
                request_id=request_id,
                model_name=model_id,
                input_tokens=0,
                output_tokens=0,
                latency_ms=latency_ms,
                status="provider_error",
            )
            raise LLMProviderError(f"Gemini API temporary error (HTTP {response.status_code}).")

        # Validate native Gemini JSON payload structure
        try:
            data = response.json()
        except Exception as err:
            logger.error("Failed to decode Gemini JSON response: %s", err)
            raise LLMInvalidResponse(f"Gemini response is not valid JSON: {err}") from err

        if not isinstance(data, dict):
            raise LLMInvalidResponse("Gemini response body is not a JSON object.")

        if "error" in data:
            err_data = data["error"]
            err_code = err_data.get("code") if isinstance(err_data, dict) else None
            logger.error("Gemini returned API error object (code=%s)", err_code)
            raise LLMProviderError("Gemini API returned an error response.")

        prompt_feedback = data.get("promptFeedback")
        if isinstance(prompt_feedback, dict) and prompt_feedback.get("blockReason"):
            raise LLMInvalidResponse("Gemini blocked prompt output.")

        candidates = data.get("candidates")
        if not candidates or not isinstance(candidates, list):
            raise LLMInvalidResponse("Gemini response contains missing or empty candidates.")

        first_candidate = candidates[0]
        if not isinstance(first_candidate, dict):
            raise LLMInvalidResponse("Gemini candidate item is not a valid JSON object.")

        finish_reason = str(first_candidate.get("finishReason", "") or "")
        if finish_reason == "SAFETY":
            raise LLMInvalidResponse("Gemini candidate stopped due to safety policy.")

        content_obj = first_candidate.get("content", {})
        parts = content_obj.get("parts", []) if isinstance(content_obj, dict) else []
        raw_text_parts = [
            part.get("text", "")
            for part in parts
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        raw_text = "".join(raw_text_parts).strip()
        if not raw_text:
            raise LLMInvalidResponse("Gemini candidate returned empty text content.")

        usage = data.get("usageMetadata", {})
        input_tokens = int(usage.get("promptTokenCount", 0)) if isinstance(usage, dict) else 0
        if isinstance(usage, dict) and "candidatesTokenCount" in usage:
            output_tokens = int(usage.get("candidatesTokenCount", 0))
        elif isinstance(usage, dict) and "totalTokenCount" in usage:
            output_tokens = max(0, int(usage.get("totalTokenCount", 0)) - input_tokens)
        else:
            output_tokens = 0

        logger.info(
            "Gemini call completed | model=%s latency_ms=%.2f in_tokens=%d out_tokens=%d finish_reason=%s attempt=%d",
            model_id,
            latency_ms,
            input_tokens,
            output_tokens,
            finish_reason or "UNKNOWN",
            attempt,
        )

        return raw_text, input_tokens, output_tokens, latency_ms, finish_reason

    async def generate_recipes(
        self,
        pantry_items: list[PantryItemInput],
        meal_type: MealType,
        servings: int,
        user_id: int | None = None,
        request_id: str | None = None,
        exclude_titles: list[str] | None = None,
        **kwargs: Any,
    ) -> list[Recipe]:
        """Generates 1 to 3 validated Persian recipes from pantry items with one-shot retry validation."""
        cleaned_excludes = [t.strip() for t in (exclude_titles or []) if t and t.strip()][:30]
        excluded_norms = {
            normalize_persian_text(t)
            for t in cleaned_excludes
            if normalize_persian_text(t)
        }
        initial_prompt = build_user_prompt(
            pantry_items,
            meal_type,
            servings,
            exclude_titles=cleaned_excludes,
        )

        # Attempt 1
        raw_text, in_tok1, out_tok1, lat1, finish1 = await self._call_model(
            initial_prompt, attempt=1, user_id=user_id, request_id=request_id
        )
        first_error_msg = ""
        attempt1_valid: list[Recipe] = []
        try:
            if finish1 == "MAX_TOKENS":
                raise _GeminiTruncatedResponse(
                    "خروجی قبلی به دلیل رسیدن به سقف طول پاسخ (finishReason=MAX_TOKENS) ناقص بود؛ لطفاً کمی فشرده‌تر اما با ساختار کامل JSON ارسال کنید."
                )
            parsed_recipes = _parse_and_validate_recipes(raw_text)
            val1 = validate_and_normalize_recipes(parsed_recipes, pantry_items, meal_type)
            attempt1_valid = val1.valid_recipes
            repeated_titles = [
                r.title for r in val1.valid_recipes if _is_excluded_title(r.title, excluded_norms)
            ]
            if (
                len(val1.valid_recipes) == len(parsed_recipes)
                and len(val1.valid_recipes) > 0
                and not repeated_titles
            ):
                log_llm_telemetry(
                    user_id=user_id,
                    request_id=request_id,
                    model_name=self.config.gemini_model,
                    input_tokens=in_tok1,
                    output_tokens=out_tok1,
                    latency_ms=lat1,
                    status="success",
                    retry_required=False,
                    from_cache=False,
                    is_fake=False,
                )
                return val1.valid_recipes[:3]

            reasons = list(val1.rejection_reasons)
            if repeated_titles:
                reasons.append(
                    "دستورهای تکراری که باید با غذاهای کاملاً جدید جایگزین شوند: "
                    + "، ".join(repeated_titles)
                )
            first_error_msg = "\n".join(reasons) or "Some recipes failed semantic validation."
            logger.warning(
                "First Gemini validation flagged issues (%d/%d valid, %d repeated); triggering one-shot retry.",
                len(val1.valid_recipes),
                len(parsed_recipes),
                len(repeated_titles),
            )
        except ValueError as first_err:
            first_error_msg = str(first_err)
            logger.warning(
                "First Gemini response validation failed; triggering one-shot retry. Reason: %s",
                first_err,
            )

        # Attempt 2 (One-shot retry with correction feedback)
        retry_prompt = build_retry_prompt(initial_prompt, raw_text, first_error_msg)
        raw_retry_text, in_tok2, out_tok2, lat2, finish2 = await self._call_model(
            retry_prompt, attempt=2, user_id=user_id, request_id=request_id
        )
        total_in = in_tok1 + in_tok2
        total_out = out_tok1 + out_tok2
        total_lat = lat1 + lat2
        try:
            if finish2 == "MAX_TOKENS":
                raise _GeminiTruncatedResponse(
                    "Gemini response truncated due to output token limit (MAX_TOKENS)."
                )
            parsed_retry = _parse_and_validate_recipes(raw_retry_text)
            val2 = validate_and_normalize_recipes(parsed_retry, pantry_items, meal_type)
            final_valid = _select_fresh_recipes(val2.valid_recipes, attempt1_valid, excluded_norms)
            if not final_valid:
                raise ValueError(
                    "\n".join(val2.rejection_reasons) or "No valid recipes passed backend validation after retry."
                )

            log_llm_telemetry(
                user_id=user_id,
                request_id=request_id,
                model_name=self.config.gemini_model,
                input_tokens=total_in,
                output_tokens=total_out,
                latency_ms=total_lat,
                status="success",
                retry_required=True,
                from_cache=False,
                is_fake=False,
            )
            return final_valid
        except ValueError as second_err:
            if attempt1_valid:
                log_llm_telemetry(
                    user_id=user_id,
                    request_id=request_id,
                    model_name=self.config.gemini_model,
                    input_tokens=total_in,
                    output_tokens=total_out,
                    latency_ms=total_lat,
                    status="success",
                    retry_required=True,
                    from_cache=False,
                    is_fake=False,
                )
                return _select_fresh_recipes(attempt1_valid, [], excluded_norms)

            log_llm_telemetry(
                user_id=user_id,
                request_id=request_id,
                model_name=self.config.gemini_model,
                input_tokens=total_in,
                output_tokens=total_out,
                latency_ms=total_lat,
                status="failed",
                retry_required=True,
                from_cache=False,
                is_fake=False,
            )
            logger.error(
                "Second Gemini response validation failed after retry. Reason: %s",
                second_err,
            )
            raise LLMInvalidResponse(
                f"Gemini generated invalid response after retry: {second_err}"
            ) from second_err
