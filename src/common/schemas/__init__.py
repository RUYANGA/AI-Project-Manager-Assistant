"""Schemas shared by every module."""

from src.common.schemas.error import ErrorDetail, ErrorResponse, error_responses

__all__ = [
    "ErrorDetail",
    "ErrorResponse",
    "error_responses",
]
