"""Contract for sending email (verification codes, password resets...)."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class EmailSender(Protocol):
    def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
        """Send an email with a plain-text body and an optional HTML version.

        Must not raise when delivery fails: log instead.
        """
        ...
