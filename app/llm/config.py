from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMConfig(BaseSettings):
    """Configuration settings for LLM Core (Fake offline mode or Google Gemini API)."""

    llm_mode: str = Field(default="fake", description="Mode: 'fake' or 'real'")
    llm_provider: str = Field(default="google", description="Real LLM provider: 'google'")
    gemini_api_key: str = Field(default="", description="Google AI Studio Gemini API key")
    gemini_model: str = Field(
        default="gemini-3.5-flash-lite",
        description="Google Gemini model identifier",
    )
    gemini_base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta",
        description="Google Gemini REST API base URL",
    )
    llm_timeout_seconds: float = Field(
        default=60.0,
        description="Timeout in seconds for LLM calls",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


def get_llm_config() -> LLMConfig:
    """Returns configuration instance loaded from .env / environment variables."""
    return LLMConfig()
