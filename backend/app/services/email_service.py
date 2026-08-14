"""SMTP email sending (stdlib only, so it is trivially mockable in tests)."""

from __future__ import annotations

import html
import logging
import re
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)


def _strip_html(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html).strip()


def send_email(to: str, subject: str, html_body: str, text_body: Optional[str] = None) -> None:
    """Send a multipart (text + html) email via the configured SMTP server."""
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((settings.smtp_from_name, settings.smtp_from_email))
    message["To"] = to
    message.set_content(text_body or _strip_html(html_body))
    message.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def send_hr_resolution_email(to_email: str, employee_question: str, hr_answer: str) -> None:
    """Notify an employee that HR answered their previously unanswered question."""
    subject = "Your HR question has been answered"
    # Both halves are free text an employee typed or HR wrote, so they are
    # escaped before going into the HTML part.
    question = html.escape(employee_question)
    answer = html.escape(hr_answer)
    html_body = f"""\
<div style="font-family: Arial, sans-serif; line-height: 1.5; color: #1a1a1a;">
  <p>Hello,</p>
  <p>HR has responded to your question:</p>
  <blockquote style="border-left: 3px solid #ccc; margin: 0; padding: 8px 16px; color: #555;">
    {question}
  </blockquote>
  <p><strong>HR's response:</strong></p>
  <p>{answer}</p>
  <p style="margin-top: 24px; color: #888; font-size: 12px;">
    You can also see this reply in the HR Vichar app.
  </p>
</div>
"""
    # The plain-text alternative is built from the originals, so escaping the
    # HTML part doesn't leak entities into it.
    text_body = (
        "Hello,\n\nHR has responded to your question:\n\n"
        f"  {employee_question}\n\nHR's response:\n\n{hr_answer}\n\n"
        "You can also see this reply in the HR Vichar app.\n"
    )
    send_email(to_email, subject, html_body, text_body)
