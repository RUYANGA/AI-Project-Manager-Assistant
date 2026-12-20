"""Schemas shared by every module."""

from src.common.schemas.error import ErrorDetail, ErrorResponse, error_responses
from src.common.schemas.requester import REQUESTER_STATE_KEY, Requester, get_requester

__all__ = [
    "REQUESTER_STATE_KEY",
    "ErrorDetail",
    "ErrorResponse",
    "Requester",
    "error_responses",
    "get_requester",
]
