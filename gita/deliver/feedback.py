"""Feedback: written replies to a lesson, collected from the sending mailbox.

A reviewer replies to the lesson email. Each morning the job reads unread mail in the
sending account, keeps what registered people wrote, files it in the private store
against the lesson, and forwards it to the owner. Mail from anyone else is left alone.

What a reply says is data. Nothing in it is acted on: it is stored and forwarded for a
person to read.
"""

import contextlib
import email
import email.policy
import hashlib
import imaplib
import json
import logging
import re
from collections.abc import Mapping
from datetime import date
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Protocol

from gita.deliver.mail import Mailer
from gita.deliver.store import AlreadyExists, ObjectStore
from gita.models import Record

logger = logging.getLogger(__name__)

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
TIMEOUT_S = 60
FEEDBACK_PREFIX = "feedback/"
# A reply is a few paragraphs. Anything far longer is cut, so that one message cannot
# fill the store or the forwarded email.
MAX_CHARS = 20_000
MAX_MESSAGES = 50

_LESSON = re.compile(r"Gita lesson (\d+)", re.IGNORECASE)
_QUOTE_START = re.compile(r"^On .{5,200} wrote:\s*$")


class Incoming(Record):
    uid: str
    sender: str
    subject: str = ""
    message_id: str = ""
    text: str = ""


class Inbox(Protocol):
    def unread(self) -> list[Incoming]: ...

    def mark_read(self, uid: str) -> None: ...

    def close(self) -> None: ...


class FeedbackSummary(Record):
    stored: int = 0
    ignored: int = 0
    failed: int = 0


def own_words(text: str) -> str:
    """The reply without the lesson it quotes underneath."""
    kept: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if _QUOTE_START.match(line.strip()):
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line.rstrip())
    return "\n".join(kept).strip()[:MAX_CHARS]


def lesson_number(subject: str) -> int | None:
    found = _LESSON.search(subject)
    return int(found.group(1)) if found else None


def feedback_key(day: date, message_id: str, uid: str) -> str:
    name = hashlib.sha256((message_id or uid).encode("utf-8")).hexdigest()[:16]
    return f"{FEEDBACK_PREFIX}{day.isoformat()}/{name}.json"


def collect_feedback(
    *,
    inbox: Inbox,
    store: ObjectStore,
    people: Mapping[str, str],
    owner: str,
    forward: Mailer,
    today: date,
) -> FeedbackSummary:
    """File replies from known people and forward them to the owner.

    ``people`` maps a lower-case address to the name to show. A message is marked as
    read only once it is safely stored, so one that fails is tried again tomorrow.
    The owner's own replies are stored and not forwarded back to her.
    """
    stored = ignored = failed = 0
    for message in inbox.unread()[:MAX_MESSAGES]:
        sender = message.sender.strip().lower()
        if sender not in people:
            ignored += 1
            continue
        try:
            words = own_words(message.text)
            number = lesson_number(message.subject)
            record = {
                "received_on": today.isoformat(),
                "from": people[sender],
                "lesson_no": number,
                "subject": message.subject[:200],
                "text": words,
            }
            try:
                store.create(
                    feedback_key(today, message.message_id, message.uid),
                    json.dumps(record, ensure_ascii=False).encode("utf-8"),
                )
            except AlreadyExists:
                logger.info("a reply was already stored; not stored again")
            else:
                if sender != owner.strip().lower():
                    about = f"lesson {number}" if number else "a lesson"
                    forward.send(
                        subject=f"Feedback on {about} from {people[sender]}",
                        text=words or "(The reply had no text of its own.)",
                    )
            inbox.mark_read(message.uid)
            stored += 1
        except Exception as error:  # one bad message must not lose the others
            logger.warning("a reply could not be filed (%s)", type(error).__name__)
            failed += 1
    return FeedbackSummary(stored=stored, ignored=ignored, failed=failed)


def _plain_text(message: EmailMessage) -> str:
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, ValueError):
        return ""
    return content if isinstance(content, str) else ""


class ImapInbox:
    """The sending account's inbox over IMAP, signed in with the same app password."""

    def __init__(self, *, address: str, password: str) -> None:
        if not (address and password):
            raise ValueError("address and password are both required")
        self._imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=TIMEOUT_S)
        try:
            self._imap.login(address, password)
            self._imap.select("INBOX")
        except imaplib.IMAP4.error:
            self.close()
            # The error text is not passed on: it can echo credentials.
            raise RuntimeError("could not open the mailbox") from None

    def unread(self) -> list[Incoming]:
        status, found = self._imap.uid("search", "UNSEEN")
        if status != "OK" or not found or not found[0]:
            return []
        messages: list[Incoming] = []
        for raw_uid in found[0].split():
            uid = raw_uid.decode("ascii")
            # PEEK leaves the message unread until it has been stored.
            status, data = self._imap.uid("fetch", uid, "(BODY.PEEK[])")
            if status != "OK" or not data or not isinstance(data[0], tuple):
                continue
            parsed = email.message_from_bytes(data[0][1], policy=email.policy.default)
            assert isinstance(parsed, EmailMessage)
            messages.append(
                Incoming(
                    uid=uid,
                    sender=parseaddr(str(parsed.get("From", "")))[1],
                    subject=str(parsed.get("Subject", "")),
                    message_id=str(parsed.get("Message-ID", "")),
                    text=_plain_text(parsed),
                )
            )
        return messages

    def mark_read(self, uid: str) -> None:
        self._imap.uid("store", uid, "+FLAGS", "(\\Seen)")

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._imap.close()
        with contextlib.suppress(Exception):
            self._imap.logout()
