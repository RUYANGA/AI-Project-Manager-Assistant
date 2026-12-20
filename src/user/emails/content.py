"""The rendered parts of one email."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EmailContent:
    """Subject plus a plain-text and an HTML version of the same message."""

    subject: str
    text: str
    html: str
