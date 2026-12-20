from typing import Any

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Standard error payload returned across Safreyar backend endpoints."""

    detail: str = Field(..., description="Human-readable error message")
    error_code: str = Field(..., description="Machine-readable error code")


def error_responses(*entries: tuple[int, str, str]) -> dict[int | str, dict[str, Any]]:
    """Builds FastAPI `responses=` metadata listing error codes per HTTP status."""
    grouped: dict[int, list[tuple[str, str]]] = {}
    for status_code, error_code, description in entries:
        grouped.setdefault(status_code, []).append((error_code, description))

    result: dict[int | str, dict[str, Any]] = {}
    for status_code, items in grouped.items():
        codes = ", ".join(code for code, _ in items)
        desc = " | ".join(f"{code}: {text}" for code, text in items)
        examples = {
            code: {
                "summary": code,
                "value": {"detail": text, "error_code": code},
            }
            for code, text in items
        }
        result[status_code] = {
            "model": ErrorResponse,
            "description": f"[{codes}] {desc}",
            "content": {"application/json": {"examples": examples}},
        }
    return result
