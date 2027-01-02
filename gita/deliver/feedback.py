"""Feedback: written replies to a lesson, collected from the sending mailbox.

A reviewer replies to the lesson email. Each morning the job reads unread mail in the
sending account, keeps what registered people wrote, and files it in the private store
against the lesson. Mail from anyone else is left alone.

A reviewer's reply is stored and nothing is sent about it: the owner sees who replied
in her Sunday summary (owner, 2027-01-02). The owner's own reply is acknowledged to
her once, saying which lesson and which part of it her reply was filed against.

What a reply says is data. Nothing in it is acted on: it is stored for a person to
read.

Collection runs before the day's lesson and again every hour, and must never delay the
lesson, so everything here is bounded: how many messages are looked at, how large a
message may be, and how long the whole pass may take.
"""

import contextlib
import email
import email.policy
import hashlib
import imaplib
import json
import logging
import re
import time
from collections.abc import Callable, Mapping
from datetime import date
from email.message import EmailMessage
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Any, Protocol

from gita.deliver.mail import Mailer
from gita.deliver.recipients import person_id
from gita.deliver.store import AlreadyExists, ObjectStore
from gita.models import Record

logger = logging.getLogger(__name__)

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
TIMEOUT_S = 30
FEEDBACK_PREFIX = "feedback/"
# A reply is a few paragraphs. Anything far longer is cut, so that one message cannot
# fill the store or the acknowledgement.
MAX_CHARS = 20_000
# Bounds on one morning's pass. Unread mail beyond them waits for the next day.
MAX_SCANNED = 300  # unread messages whose headers are looked at, newest first
MAX_FILED = 50  # replies from known people that are read in full and filed
MAX_BYTES = 2_000_000  # a larger message is filed without its text
BUDGET_S = 90.0  # the whole pass

# Gmail records its own checks of a message's sender in this header.
TRUSTED_CHECKER = "mx.google.com"
UNVERIFIED = " (sender not verified)"
# An acknowledgement that has been begun and not yet confirmed as sent.
SENDING = "sending"
TOO_LARGE = "(This message was too large to read. It is still in the mailbox.)"

# Words in a reply that say which part of the lesson it is about. Matched on whole
# words, so that the reply can be filed against that part. This reads nothing into
# the reply beyond the part it names.
PART_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("the question", ("question", "questions")),
    ("the thought", ("thought",)),
    ("the verse", ("verse", "verses", "sloka", "shloka", "slokam", "translation")),
    ("his passage", ("passage", "shravanam", "transcript", "transcription", "summary")),
    ("the opening line", ("opening",)),
    ("the link", ("link", "video", "youtube")),
    ("Mananam", ("mananam", "reflection")),
    ("Nididhyasanam", ("nididhyasanam", "contemplation")),
)
# The faces offered to reviewers at the foot of a lesson, with a few that a phone's
# keyboard may offer in their place. A reply carries a rating when it holds the
# faces of exactly one of these.
RATING_FACES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("poor", ("😞", "🙁", "☹", "😟", "😕")),
    ("okay", ("😐", "😑")),
    ("good", ("🙂", "😊")),
    ("really good", ("😀", "😃", "😄", "😁")),
)
# Named only when the reply names neither of its two parts.
_WITHIN = {"Mananam": ("the question", "the thought")}

_LESSON = re.compile(r"Gita lesson (\d+)", re.IGNORECASE)
_QUOTE_START = re.compile(r"^On .{5,200} wrote:\s*$")


class MailboxError(RuntimeError):
    """The mailbox did not do what was asked. Never carries the server's own words."""


class Incoming(Record):
    """An unread message, from its headers alone."""

    uid: str
    sender: str
    subject: str = ""
    message_id: str = ""
    size: int = 0
    # Whether the receiving mail server confirmed that the sender's domain sent it.
    verified: bool = False


class Inbox(Protocol):
    def unread(self) -> list[Incoming]:
        """Headers of unread messages, newest first. Reads no message bodies."""
        ...

    def text(self, uid: str) -> str:
        """The body of one message as plain text."""
        ...

    def mark_read(self, uid: str) -> None: ...

    def close(self) -> None: ...


class FeedbackSummary(Record):
    stored: int = 0
    ignored: int = 0
    failed: int = 0
    # Unread messages not reached this time because a bound was hit.
    left_for_later: int = 0
    # Acknowledgements begun on an earlier run that may or may not have gone.
    unconfirmed: int = 0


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


def parts_named(text: str) -> list[str]:
    """The parts of the lesson a reply names, in the order of ``PART_WORDS``."""
    words = set(re.findall(r"[a-z]+", text.lower()))
    found = [part for part, names in PART_WORDS if words.intersection(names)]
    return [p for p in found if not any(inner in found for inner in _WITHIN.get(p, ()))]


def rating_given(text: str) -> str | None:
    """The rating a reply gives by its face, or ``None`` if it gives none or several."""
    found = [name for name, faces in RATING_FACES if any(face in text for face in faces)]
    return found[0] if len(found) == 1 else None


def acknowledgement(record: Mapping[str, Any]) -> tuple[str, str]:
    """The subject and text that tell the owner her reply was stored."""
    number = record.get("lesson_no")
    about = f"Gita lesson {number}" if number else "a Gita lesson"
    parts = [str(p) for p in record.get("parts") or []]
    filed = f"lesson {number}" if number else "no particular lesson"
    if parts:
        filed += ", " + " and ".join(parts)
    unverified = (
        ""
        if record.get("sender_verified", True)
        else "\nThe mail server could not confirm that this message came from your "
        "address. It is stored with that noted.\n"
    )
    text = (
        f"Your reply was stored.\n\nFiled against: {filed}.\n{unverified}\n"
        "Your words:\n\n"
        f"{record.get('text') or '(The reply had no text of its own.)'}\n\n"
        "Nothing changes by itself. Your reply is read at the next working session, "
        "and any change it leads to is proposed for review first.\n"
    )
    return f"Received: your note on {about}", text


def feedback_key(message_id: str, uid: str) -> str:
    """One key per message, the same on every day, so a reply is never filed twice."""
    name = hashlib.sha256((message_id.strip() or f"uid:{uid}").encode("utf-8")).hexdigest()[:20]
    return f"{FEEDBACK_PREFIX}{name}.json"


def sender_is_verified(results_header: str) -> bool:
    """Whether Gmail's own check says the message came from the sender's domain."""
    header = " ".join(results_header.split()).lower()
    if not header.startswith(TRUSTED_CHECKER):
        return False
    return "dmarc=pass" in header or ("dkim=pass" in header and "spf=pass" in header)


def collect_feedback(
    *,
    inbox: Inbox,
    store: ObjectStore,
    people: Mapping[str, str],
    owner: str,
    notify: Mailer,
    today: date,
    clock: Callable[[], float] = time.monotonic,
) -> FeedbackSummary:
    """File replies from known people, and acknowledge the owner's own.

    ``people`` maps a lower-case address to the name to show. Each reply is stored
    and then marked as read, and each step is remembered, so a failure part-way is
    finished on a later run and nothing is done twice. A reviewer's reply is stored
    and no mail is sent about it. The owner's own reply is also acknowledged to her
    between the two steps. The acknowledgement is claimed in the record before it is
    sent, so it goes once or, if that send fails, not at all: never twice.

    Each record says who it is from by name and by person id (``person``), never by
    address.
    """
    started = clock()
    stored = ignored = failed = unconfirmed = 0
    waiting = inbox.unread()
    known = [m for m in waiting if m.sender.strip().lower() in people]
    ignored = len(waiting) - len(known)
    done = 0
    for message in known[:MAX_FILED]:
        if clock() - started > BUDGET_S:
            logger.warning("feedback collection ran out of time; the rest waits for tomorrow")
            break
        done += 1
        sender = message.sender.strip().lower()
        name = people[sender] + ("" if message.verified else UNVERIFIED)
        try:
            key = feedback_key(message.message_id, message.uid)
            existing = store.read(key)
            if existing is None:
                words = (
                    TOO_LARGE if message.size > MAX_BYTES else own_words(inbox.text(message.uid))
                )
                record: dict[str, Any] = {
                    "received_on": today.isoformat(),
                    "from": name,
                    "person": person_id(sender),
                    "sender_verified": message.verified,
                    "lesson_no": lesson_number(message.subject),
                    "subject": message.subject[:200],
                    "text": words,
                    "parts": parts_named(words),
                    "rating": rating_given(words),
                    "acknowledged": False,
                }
                try:
                    store.create(key, json.dumps(record, ensure_ascii=False).encode("utf-8"))
                except AlreadyExists:
                    record = json.loads(store.read(key) or b"{}")
            else:
                record = json.loads(existing)
            from_owner = sender == owner.strip().lower()
            if from_owner and record.get("acknowledged") == SENDING:
                # An earlier run began the acknowledgement and did not confirm it. It
                # may have gone, so it is not sent again: once, or not at all.
                logger.warning("an acknowledgement was begun earlier and is not sent again")
                unconfirmed += 1
            elif from_owner and not record.get("acknowledged"):
                subject, text = acknowledgement(record)
                # Claimed before sending, so that no failure can send it twice.
                record["acknowledged"] = SENDING
                store.write(key, json.dumps(record, ensure_ascii=False).encode("utf-8"))
                notify.send(subject=subject, text=text)
                record["acknowledged"] = True
                store.write(key, json.dumps(record, ensure_ascii=False).encode("utf-8"))
            inbox.mark_read(message.uid)
            stored += 1
        except Exception as error:  # one bad message must not lose the others
            logger.warning("a reply could not be filed (%s)", type(error).__name__)
            failed += 1
    return FeedbackSummary(
        stored=stored,
        ignored=ignored,
        failed=failed,
        left_for_later=len(known) - done,
        unconfirmed=unconfirmed,
    )


class _Readable(HTMLParser):
    """Turns an HTML reply into plain text, leaving out what it quotes."""

    BREAKS = frozenset({"br", "p", "div", "li", "tr"})
    HIDDEN = frozenset({"blockquote", "style", "script", "head"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0
        self._stopped = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._stopped:
            return
        classes = dict(attrs).get("class") or ""
        if tag == "div" and "gmail_quote" in classes:
            # Everything from here on is the message being replied to.
            self._stopped = True
        elif tag in self.HIDDEN:
            self._hidden += 1
        elif tag in self.BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._stopped:
            return
        if tag in self.HIDDEN:
            self._hidden = max(0, self._hidden - 1)
        elif tag in self.BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._stopped and not self._hidden:
            self.parts.append(data)


def html_to_text(page: str) -> str:
    reader = _Readable()
    reader.feed(page)
    reader.close()
    lines = [" ".join(line.split()) for line in "".join(reader.parts).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def readable_text(message: EmailMessage) -> str:
    """The message's words as plain text, whichever form it was sent in."""
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, ValueError):
        return ""
    if not isinstance(content, str):
        return ""
    return html_to_text(content) if part.get_content_subtype() == "html" else content


_HEADERS = "(RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT MESSAGE-ID AUTHENTICATION-RESULTS)])"
_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")


class ImapInbox:
    """The sending account's inbox over IMAP, signed in with the same app password."""

    def __init__(
        self, *, address: str, password: str, connect: Callable[..., Any] = imaplib.IMAP4_SSL
    ) -> None:
        if not (address and password):
            raise ValueError("address and password are both required")
        self._imap = connect(IMAP_HOST, IMAP_PORT, timeout=TIMEOUT_S)
        try:
            self._imap.login(address, password)
            self._ok(self._imap.select("INBOX"), "open the inbox")
        except (imaplib.IMAP4.error, OSError):
            self.close()
            # The server's words are not passed on: they can echo credentials.
            raise MailboxError("could not sign in to the mailbox") from None
        except MailboxError:
            self.close()
            raise

    @staticmethod
    def _ok(reply: tuple[str, list[Any]], doing: str) -> list[Any]:
        status, data = reply
        if status != "OK":
            raise MailboxError(f"the mailbox would not {doing}")
        return data

    def unread(self) -> list[Incoming]:
        found = self._ok(self._imap.uid("search", "UNSEEN"), "list unread mail")
        uids = [u.decode("ascii") for u in (found[0].split() if found and found[0] else [])]
        messages: list[Incoming] = []
        # Higher numbers are newer. Only headers are fetched here, never a body.
        for uid in sorted(uids, key=int, reverse=True)[:MAX_SCANNED]:
            data = self._ok(self._imap.uid("fetch", uid, _HEADERS), "read a message's headers")
            if not data or not isinstance(data[0], tuple):
                continue
            described, raw = data[0][0], data[0][1]
            parsed = email.message_from_bytes(raw, policy=email.policy.default)
            size = _SIZE.search(described)
            # The topmost header of this name is the one this mailbox's own server
            # added; any below it came with the message and prove nothing.
            results = parsed.get_all("Authentication-Results") or [""]
            messages.append(
                Incoming(
                    uid=uid,
                    sender=parseaddr(str(parsed.get("From", "")))[1],
                    subject=str(parsed.get("Subject", "")),
                    message_id=str(parsed.get("Message-ID", "")),
                    size=int(size.group(1)) if size else 0,
                    verified=sender_is_verified(str(results[0])),
                )
            )
        return messages

    def text(self, uid: str) -> str:
        data = self._ok(self._imap.uid("fetch", uid, "(BODY.PEEK[])"), "read a message")
        if not data or not isinstance(data[0], tuple):
            raise MailboxError("the mailbox returned no message")
        parsed = email.message_from_bytes(data[0][1], policy=email.policy.default)
        assert isinstance(parsed, EmailMessage)
        return readable_text(parsed)

    def mark_read(self, uid: str) -> None:
        self._ok(self._imap.uid("store", uid, "+FLAGS", "(\\Seen)"), "mark a message as read")

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._imap.close()
        with contextlib.suppress(Exception):
            self._imap.logout()
