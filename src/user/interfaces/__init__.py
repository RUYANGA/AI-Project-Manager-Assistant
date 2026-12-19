"""Contracts (interfaces) of the user module."""

from src.user.interfaces.email_sender import EmailSender
from src.user.interfaces.user_repository import UserRepositoryInterface

__all__ = [
    "EmailSender",
    "UserRepositoryInterface",
]
