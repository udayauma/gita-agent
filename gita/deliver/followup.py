"""Following up with reviewers, gently.

Reviewers are busy people doing the owner a favour. Two things happen here, and
neither chases anyone:

* a weekly summary, sent only to the owner, of who replied and who was quiet;
* a reminder to one reviewer, sent only when the owner asks for it, and held back
  by a few fixed rules so that it stays rare.

The rule for whether a reminder may go is one function, ``reminder_refusal``. The
summary uses it to tell the owner what is possible, and the reminder uses it to decide.
"""

import json
import logging
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Literal

from gita.deliver.feedback import FEEDBACK_PREFIX
from gita.deliver.mail import Mailer
from gita.deliver.recipients import (
    Recipient,
    RecipientError,
    normalise,
    person_id,
    record_reminder,
)
from gita.deliver.store import AlreadyExists, ObjectStore
from gita.models import Record

logger = logging.getLogger(__name__)

SUMMARY_SUBJECT = "Gita Sadhana: this week's feedback"
REMINDER_SUBJECT = "A gentle note from Gita Sadhana"
SUMMARIES_PREFIX = "summaries/"
SUNDAY = 6
# The summary covers today and the six days before it, so two Sundays never overlap.
SUMMARY_DAYS = 7
# A reminder waits this long after a reply, and after an earlier reminder.
QUIET_DAYS = 14
# After this many reminders with no reply, no more are sent until the person replies.
MAX_REMINDERS = 2

SummaryOutcome = Literal[
    "sent", "not_sunday", "no_reviewers", "already_sent", "unconfirmed", "dry_run"
]


class FollowupError(ValueError):
    """What was asked cannot be done, for a reason the owner can read."""


class ReminderNotRecorded(RuntimeError):
    """The reminder went out, but the list of reviewers could not be updated."""


class Reply(Record):
    """One stored reply, as far as following up needs it. Never its words."""

    # The sender's person id; empty for a reply filed before replies carried one.
    person: str = ""
    received_on: date
    lesson_no: int | None = None


class Reminder(Record):
    """What happened when a reminder was asked for."""

    name: str
    allowed: bool
    # Why it was refused; empty when it was allowed.
    reason: str = ""
    sent: bool = False
    subject: str = REMINDER_SUBJECT
    text: str = ""


def summary_key(day: date) -> str:
    return f"{SUMMARIES_PREFIX}{day.isoformat()}.json"


def read_replies(store: ObjectStore) -> list[Reply]:
    """Every stored reply. One that cannot be read is passed over, not fatal."""
    replies: list[Reply] = []
    for key in store.list(FEEDBACK_PREFIX):
        try:
            record = json.loads(store.read(key) or b"")
            number = record.get("lesson_no")
            replies.append(
                Reply(
                    person=str(record.get("person") or ""),
                    received_on=date.fromisoformat(record["received_on"]),
                    lesson_no=number if isinstance(number, int) else None,
                )
            )
        except Exception as error:
            logger.warning("a stored reply could not be read (%s)", type(error).__name__)
    return replies


def last_reply_on(replies: Sequence[Reply], person: str) -> date | None:
    return max((r.received_on for r in replies if r.person and r.person == person), default=None)


def reminder_refusal(reviewer: Recipient, last_reply: date | None, today: date) -> str | None:
    """Why a reminder may not go to this reviewer today, or ``None`` if it may.

    Three rules: not within fourteen days of their last reply; not within fourteen
    days of the last reminder; and no more than two reminders without a reply.
    """
    if last_reply is not None and (today - last_reply).days < QUIET_DAYS:
        return (
            f"they replied on {last_reply.isoformat()}, less than {QUIET_DAYS} days ago; "
            f"one can go from {(last_reply + timedelta(days=QUIET_DAYS)).isoformat()}"
        )
    reminded = reviewer.last_reminded_on
    # A reply after the last reminder starts the count again, even if the stored
    # count was not reset when the reply was filed.
    replied_since = last_reply is not None and reminded is not None and last_reply > reminded
    if not replied_since and reviewer.reminders_since_reply >= MAX_REMINDERS:
        return (
            f"{MAX_REMINDERS} reminders have gone without a reply; "
            "no more are sent until they reply"
        )
    if reminded is not None and (today - reminded).days < QUIET_DAYS:
        return (
            f"a reminder went on {reminded.isoformat()}, less than {QUIET_DAYS} days ago; "
            f"another can go from {(reminded + timedelta(days=QUIET_DAYS)).isoformat()}"
        )
    return None


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word.removesuffix('y') + 'ies'}"


def _this_week(week: Sequence[Reply]) -> str:
    numbers = sorted({r.lesson_no for r in week if r.lesson_no is not None})
    unnumbered = sum(1 for r in week if r.lesson_no is None)
    line = f"{_plural(len(week), 'reply')} this week"
    if numbers:
        listed = (
            str(numbers[0])
            if len(numbers) == 1
            else ", ".join(str(n) for n in numbers[:-1]) + f" and {numbers[-1]}"
        )
        line += f", on lesson{'' if len(numbers) == 1 else 's'} {listed}"
        if unnumbered:
            line += f", and {unnumbered} not tied to a lesson number"
    else:
        line += ", not tied to a lesson number"
    return line + "."


def build_summary(reviewers: Sequence[Recipient], replies: Sequence[Reply], today: date) -> str:
    """The owner's weekly summary as plain text. Names or masked addresses only."""
    first_day = today - timedelta(days=SUMMARY_DAYS - 1)

    def in_week(reply: Reply) -> bool:
        return first_day <= reply.received_on <= today

    lines = [
        f"Replies from your reviewers, {first_day.isoformat()} to {today.isoformat()}.",
        "",
    ]
    for reviewer in reviewers:
        person = person_id(reviewer.email)
        week = [r for r in replies if r.person == person and in_week(r)]
        lines.append(f"{reviewer.shown_as} ({reviewer.role})")
        if week:
            lines.append(f"  {_this_week(week)}")
        else:
            last = last_reply_on(replies, person)
            lines.append(
                f"  No reply this week. Their last reply was on {last.isoformat()}."
                if last
                else "  No reply yet."
            )
            refusal = reminder_refusal(reviewer, last, today)
            lines.append(
                "  A reminder can be sent now."
                if refusal is None
                else f"  A reminder cannot be sent now: {refusal}."
            )
        lines.append("")
    unattributed = sum(1 for r in replies if not r.person and in_week(r))
    if unattributed:
        lines += [
            f"{_plural(unattributed, 'reply')} filed this week "
            f"{'does' if unattributed == 1 else 'do'} not record who sent "
            f"{'it' if unattributed == 1 else 'them'}, and "
            f"{'is' if unattributed == 1 else 'are'} not counted above.",
            "",
        ]
    lines.append("A reminder goes out only if you ask for one.")
    return "\n".join(lines) + "\n"


def send_weekly_summary(
    *,
    store: ObjectStore,
    mailer: Mailer,
    reviewers: Sequence[Recipient],
    today: date,
    dry_run: bool = False,
) -> SummaryOutcome:
    """On a Sunday, email the owner the week's summary, at most once.

    The record ``summaries/<date>.json`` is claimed before the send, created only if
    absent, so a second run that day sends nothing. If the send then fails the claim
    stays and the summary is not tried again: a missed summary costs little, and a
    second copy is what the claim is there to prevent.
    """
    if today.weekday() != SUNDAY:
        return "not_sunday"
    if not reviewers:
        return "no_reviewers"
    if dry_run:
        return "dry_run"
    key = summary_key(today)
    existing = store.read(key)
    if existing is not None:
        return _earlier(existing)
    text = build_summary(reviewers, read_replies(store), today)
    claim = {"state": "sending", "claimed_on": today.isoformat()}
    try:
        store.create(key, json.dumps(claim).encode("utf-8"))
    except AlreadyExists:
        return _earlier(store.read(key) or b"{}")
    message_id = mailer.send(subject=SUMMARY_SUBJECT, text=text)
    sent = {"state": "sent", "sent_on": today.isoformat(), "message_id": message_id}
    try:
        store.write(key, json.dumps(sent).encode("utf-8"))
    except Exception as error:  # the message has gone; the claim already prevents a repeat
        logger.warning("the summary was sent but not marked as sent (%s)", type(error).__name__)
    return "sent"


def _earlier(data: bytes) -> SummaryOutcome:
    try:
        state = json.loads(data).get("state", "sent")
    except (ValueError, AttributeError):
        state = "sending"
    return "already_sent" if state == "sent" else "unconfirmed"


def find_reviewer(reviewers: Sequence[Recipient], who: str) -> Recipient:
    """The one reviewer meant by a registered name (any capitals) or an address."""
    wanted = who.strip()
    if not wanted:
        raise FollowupError("say who the reminder is for: a registered name or an address")
    if "@" in wanted:
        try:
            address = normalise(wanted)
        except RecipientError as error:
            raise FollowupError(str(error)) from None
        found = [r for r in reviewers if r.email == address]
    else:
        found = [r for r in reviewers if r.name and r.name.casefold() == wanted.casefold()]
    if not found:
        raise FollowupError("nobody registered as a reviewer matches that name or address")
    if len(found) > 1:
        raise FollowupError(
            f"{len(found)} reviewers have that name; use the person's email address"
        )
    return found[0]


def send_reminder(
    *,
    store: ObjectStore,
    reviewers: Sequence[Recipient],
    who: str,
    text: str,
    mailer_for: Callable[[str], Mailer],
    today: date,
    dry_run: bool = False,
) -> Reminder:
    """Send one reminder to one reviewer, if the rules allow it today.

    The reminder is recorded on the reviewer only after the email has gone, so a
    failed send leaves nothing behind. A dry run sends and records nothing.
    """
    reviewer = find_reviewer(reviewers, who)
    body = text.strip() + "\n"
    if not body.strip():
        raise FollowupError("the reminder text is empty")
    last = last_reply_on(read_replies(store), person_id(reviewer.email))
    refusal = reminder_refusal(reviewer, last, today)
    result = Reminder(
        name=reviewer.shown_as, allowed=refusal is None, reason=refusal or "", text=body
    )
    if refusal is not None or dry_run:
        return result
    mailer_for(reviewer.email).send(subject=REMINDER_SUBJECT, text=body)
    logger.info("reminder sent to reviewer %s", reviewer.shown_as)
    try:
        record_reminder(store, reviewer.email, today)
    except Exception as error:
        raise ReminderNotRecorded(
            f"the reminder was sent to {reviewer.shown_as} but could not be recorded "
            f"({type(error).__name__}); do not send another for {QUIET_DAYS} days"
        ) from None
    return result.model_copy(update={"sent": True})
