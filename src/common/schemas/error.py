"""The error format shared by every endpoint, and a helper to document it."""

from typing import Any

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str = Field(examples=["project_not_found"], description="Stable, machine-readable error code.")
    message: str = Field(
        examples=["No project with id 7."], description="Explanation safe to show to a person."
    )
    details: Any | None = Field(default=None, description="Extra information, e.g. the invalid fields.")
    request_id: str | None = Field(
        default=None, description="Also in the X-Request-ID header. Quote it in bug reports."
    )


class ErrorResponse(BaseModel):
    error: ErrorDetail


_DEFAULT_DESCRIPTIONS = {
    400: "Bad request",
    401: "Missing, invalid or expired access token",
    403: "Not allowed",
    404: "Not found",
    409: "Conflict with existing data",
    422: "Validation error",
    429: "Too many requests",
    502: "An external service failed",
    503: "Service temporarily unavailable",
}


def error_responses(*codes: int, **descriptions: str) -> dict[int | str, dict[str, Any]]:
    """Reusable OpenAPI `responses=` entries, all documented with the ErrorResponse schema.

    error_responses(404, 409)                       -> default descriptions
    error_responses(404, d404="Project not found")  -> custom description
    """
    return {
        code: {
            "model": ErrorResponse,
            "description": descriptions.get(f"d{code}", _DEFAULT_DESCRIPTIONS.get(code, "Error")),
        }
        for code in codes
    }
