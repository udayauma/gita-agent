"""Sending the lesson by email. ``Mailer`` is the seam; ``SmtpMailer`` is Gmail over SMTP."""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Protocol

logger = logging.getLogger(__name__)

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
TIMEOUT_S = 60


class MailError(RuntimeError):
    """The message could not be handed to the mail server."""


class Mailer(Protocol):
    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        """Send to the configured recipient; return the Message-ID."""
        ...


def build_message(
    *, sender: str, recipient: str, subject: str, text: str, html: str | None
) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1])
    message.set_content(text)
    if html is not None:
        message.add_alternative(html, subtype="html")
    return message


class SmtpMailer:
    """Gmail SMTP with an app password. The password is held only in memory."""

    def __init__(self, *, sender: str, recipient: str, password: str) -> None:
        if not (sender and recipient and password):
            raise ValueError("sender, recipient and password are all required")
        self._sender = sender
        self._recipient = recipient
        self._password = password

    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        message = build_message(
            sender=self._sender, recipient=self._recipient, subject=subject, text=text, html=html
        )
        try:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_S, context=context) as smtp:
                smtp.login(self._sender, self._password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as error:
            # The error text is not logged or included: it can echo credentials.
            raise MailError(f"mail was not sent ({type(error).__name__})") from None
        logger.info("mail sent")
        return str(message["Message-ID"])
