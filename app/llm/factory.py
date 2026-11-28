import asyncio

from app.llm.config import get_llm_config
from app.llm.fake import FakeLLMService
from app.llm.interface import LLMService

_service_instance: LLMService | None = None
_service_signature: tuple[str, str, str, str, str, float] | None = None


def _dispose_old_service(old_service: LLMService | None) -> None:
    """Schedules asynchronous cleanup when an older cached service is replaced."""
    if old_service is None or not hasattr(old_service, "close"):
        return
    try:
        loop = asyncio.get_running_loop()
        if not loop.is_closed():
            loop.create_task(old_service.close())
    except RuntimeError:
        pass


def get_llm_service() -> LLMService:
    """Factory function returning the appropriate LLMService instance.

    Controlled by LLMConfig (reads .env / environment variables):
      - 'fake' (default): returns FakeLLMService for deterministic offline use.
      - 'real': returns GeminiLLMService connected to Google AI Studio Gemini API.
    """
    global _service_instance, _service_signature

    config = get_llm_config()
    mode = config.llm_mode.strip().lower()
    provider = config.llm_provider.strip().lower()
    signature = (
        mode,
        provider,
        config.gemini_api_key,
        config.gemini_model,
        config.gemini_base_url,
        float(config.llm_timeout_seconds),
    )

    if _service_instance is not None and _service_signature == signature:
        return _service_instance

    if mode == "real":
        if provider not in ("google", "gemini"):
            raise ValueError(
                f"Unsupported LLM_PROVIDER '{config.llm_provider}'. Expected 'google'."
            )
        try:
            from app.llm.gemini_client import GeminiLLMService

            _dispose_old_service(_service_instance)
            _service_instance = GeminiLLMService(config=config)
            _service_signature = signature
            return _service_instance
        except ImportError as err:
            raise RuntimeError(
                "GeminiLLMService requested via LLM_MODE=real, but app.llm.gemini_client could not be loaded."
            ) from err

    _dispose_old_service(_service_instance)
    _service_instance = FakeLLMService()
    _service_signature = signature
    return _service_instance


async def close_llm_service() -> None:
    """Closes any open resources (like httpx connection pools) on application shutdown."""
    global _service_instance, _service_signature
    if _service_instance is not None:
        if hasattr(_service_instance, "close"):
            await _service_instance.close()
        _service_instance = None
        _service_signature = None


def reset_llm_service() -> None:
    """Resets cached service instance (primarily used in tests)."""
    global _service_instance, _service_signature
    _service_instance = None
    _service_signature = None
