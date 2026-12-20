"""Shared email layout: table-based HTML with inline styles, which renders reliably in Gmail,
Outlook and Apple Mail, plus a matching plain-text version.

Every value is HTML-escaped here before it is placed in the page skeleton (html/base.html),
so user-provided text such as a name can never inject markup.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from string import Template

BRAND = "#4F46E5"
TEXT = "#111827"
MUTED = "#6B7280"
BORDER = "#E5E7EB"
PAGE_BG = "#F3F4F6"
CARD_BG = "#FFFFFF"
CODE_BG = "#EEF2FF"
CODE_BORDER = "#C7D2FE"
NOTE_BG = "#F9FAFB"
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
_BASE_TEMPLATE = Template((Path(__file__).parent / "html" / "base.html").read_text(encoding="utf-8"))

MONO = "'SFMono-Regular', Menlo, Consolas, 'Liberation Mono', monospace"


@dataclass(frozen=True, slots=True)
class EmailLayout:
    """Everything one email shows, in reading order."""

    app_name: str
    preheader: str  # inbox preview text, hidden in the body
    heading: str
    greeting: str
    paragraphs: Sequence[str] = ()
    code: str | None = None
    code_caption: str | None = None
    details: Sequence[tuple[str, str]] = field(default_factory=tuple)
    note: str | None = None  # security notice shown in a muted box
    sign_off: str = "Thanks"


def _paragraph(text: str) -> str:
    return (
        f'<p style="margin:0 0 16px;font-family:{FONT};font-size:16px;line-height:24px;color:{TEXT};">'
        f"{escape(text)}</p>"
    )


def _code_block(code: str, caption: str | None) -> str:
    caption_html = (
        f'<p style="margin:12px 0 0;font-family:{FONT};font-size:14px;line-height:20px;color:{MUTED};">'
        f"{escape(caption)}</p>"
        if caption
        else ""
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="margin:8px 0 24px;">'
        '<tr><td align="center" class="code-box" '
        f'style="background:{CODE_BG};border:1px solid {CODE_BORDER};border-radius:12px;padding:24px 16px;">'
        f'<div class="code" style="font-family:{MONO};font-size:34px;line-height:40px;font-weight:700;'
        f'letter-spacing:10px;color:{BRAND};padding-left:10px;">{escape(code)}</div>'
        f"{caption_html}"
        "</td></tr></table>"
    )


def _details(rows: Sequence[tuple[str, str]]) -> str:
    cells = "".join(
        "<tr>"
        f'<td style="padding:8px 16px 8px 0;font-family:{FONT};font-size:14px;color:{MUTED};'
        "width:110px;white-space:nowrap;"
        f'border-bottom:1px solid {BORDER};">{escape(label)}</td>'
        f'<td style="padding:8px 0;font-family:{FONT};font-size:14px;color:{TEXT};'
        f'border-bottom:1px solid {BORDER};">{escape(value)}</td>'
        "</tr>"
        for label, value in rows
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="margin:0 0 24px;">{cells}</table>'
    )


def _note(text: str) -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="margin:8px 0 24px;"><tr>'
        f'<td class="note" style="background:{NOTE_BG};border-left:4px solid {BRAND};border-radius:6px;'
        f'padding:12px 16px;font-family:{FONT};font-size:14px;line-height:20px;color:{MUTED};">'
        f"{escape(text)}</td></tr></table>"
    )


def render_html(email: EmailLayout) -> str:
    app = escape(email.app_name)
    body = _paragraph(email.greeting) + "".join(_paragraph(p) for p in email.paragraphs)
    if email.code:
        body += _code_block(email.code, email.code_caption)
    if email.details:
        body += _details(email.details)
    if email.note:
        body += _note(email.note)
    body += _paragraph(f"{email.sign_off},") + (
        f'<p style="margin:-12px 0 0;font-family:{FONT};font-size:16px;line-height:24px;color:{TEXT};">'
        f"The {app} team</p>"
    )

    return _BASE_TEMPLATE.substitute(
        heading=escape(email.heading),
        preheader=escape(email.preheader),
        initial=app[:1].upper(),
        app_name=app,
        body=body,
        page_bg=PAGE_BG,
        brand=BRAND,
        font=FONT,
        text=TEXT,
        card_bg=CARD_BG,
        border=BORDER,
        muted=MUTED,
    )


def render_text(email: EmailLayout) -> str:
    """Plain-text version for clients that do not show HTML (and for spam filters)."""
    lines = [email.heading, "=" * len(email.heading), "", email.greeting, ""]
    for p in email.paragraphs:
        lines += [p, ""]
    if email.code:
        lines += [f"    {email.code}", ""]
        if email.code_caption:
            lines += [email.code_caption, ""]
    for label, value in email.details:
        lines.append(f"{label}: {value}")
    if email.details:
        lines.append("")
    if email.note:
        lines += [email.note, ""]
    lines += [
        f"{email.sign_off},",
        f"The {email.app_name} team",
        "",
        "--",
        f"This is an automated message from {email.app_name}. Please do not reply.",
    ]
    return "\n".join(lines)
