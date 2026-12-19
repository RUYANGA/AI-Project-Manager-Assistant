"""Contract for sending email (verification codes, password resets...)."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class EmailSender(Protocol):
    def send(self, to: str, subject: str, body: str) -> None:
        """Send a plain-text email. Must not raise when delivery fails: log instead."""
        ...
