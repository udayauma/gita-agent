"""Sending the lesson by email. ``Mailer`` is the seam; ``SmtpMailer`` is Gmail over SMTP."""

import contextlib
import logging
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Protocol

logger = logging.getLogger(__name__)

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
TIMEOUT_S = 60
# Connecting and signing in can be retried safely: nothing has been sent yet.
CONNECT_ATTEMPTS = 3
RETRY_WAIT_S = 5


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
    # Sent as base64 so that no line of the body travels as plain "From ...". Mail
    # servers put ">" in front of such a line, and the lesson has one: the label
    # "From Chaganti garu" arrived as ">From Chaganti garu" (seen 2026-12-31).
    message.set_content(text, cte="base64")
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

    def _connect(self) -> smtplib.SMTP_SSL:
        """Connect and sign in, retrying brief failures. Nothing is sent here."""
        last: Exception | None = None
        for attempt in range(1, CONNECT_ATTEMPTS + 1):
            smtp: smtplib.SMTP_SSL | None = None
            try:
                context = ssl.create_default_context()
                smtp = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT_S, context=context)
                smtp.login(self._sender, self._password)
                return smtp
            except smtplib.SMTPAuthenticationError:
                # A wrong password will not get better by asking again.
                raise MailError("mail was not sent (SMTPAuthenticationError)") from None
            except (smtplib.SMTPException, OSError) as error:
                last = error
                if smtp is not None:
                    with contextlib.suppress(OSError):
                        smtp.close()
                logger.warning(
                    "mail connection attempt %d of %d failed (%s)",
                    attempt,
                    CONNECT_ATTEMPTS,
                    type(error).__name__,
                )
                if attempt < CONNECT_ATTEMPTS:
                    time.sleep(RETRY_WAIT_S * attempt)
        raise MailError(f"mail was not sent ({type(last).__name__})") from None

    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        message = build_message(
            sender=self._sender, recipient=self._recipient, subject=subject, text=text, html=html
        )
        smtp = self._connect()
        try:
            # Handing the message over is tried once. If it fails part-way the server
            # may or may not have accepted it, and a blind retry could send it twice.
            smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as error:
            # The error text is not logged or included: it can echo credentials.
            raise MailError(f"mail may not have been sent ({type(error).__name__})") from None
        finally:
            with contextlib.suppress(smtplib.SMTPException, OSError):
                smtp.quit()
        logger.info("mail sent")
        return str(message["Message-ID"])
