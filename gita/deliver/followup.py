"""Following up with reviewers, gently.

Reviewers are busy people doing the owner a favour. Two things happen here, and
neither chases anyone:

* a weekly summary, sent only to the owner, of who replied and who was quiet;
* a reminder to one reviewer, sent only when the owner asks for it, and held back
  by a few fixed rules so that it stays rare.

The rule for whether a reminder may go is one function, ``reminder_refusal``. The
summary uses it to tell the owner what is possible, and the reminder uses it to decide.

Nothing about reminders is kept on the reviewer's own record. Each reminder is one
object, ``reminders/<person id>/<date>.json``, claimed before the email goes and
created only if absent, so two runs cannot both send. How many reminders someone has
had since they last replied is counted from those objects and the stored replies each
time it is needed, so there is no count that can go stale.
"""

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from typing import Literal

from gita.deliver.feedback import FEEDBACK_PREFIX, UNVERIFIED
from gita.deliver.mail import Mailer
from gita.deliver.recipients import Recipient, RecipientError, normalise, person_id
from gita.deliver.store import AlreadyExists, ObjectStore
from gita.models import Record

logger = logging.getLogger(__name__)

SUMMARY_SUBJECT = "Gita Sadhana: this week's feedback"
REMINDER_SUBJECT = "A gentle note from Gita Sadhana"
SUMMARIES_PREFIX = "summaries/"
REMINDERS_PREFIX = "reminders/"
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


class ReminderUnconfirmed(RuntimeError):
    """A reminder was begun and its sending failed: it may or may not have gone."""


class Reply(Record):
    """One stored reply, as far as following up needs it. Never its words."""

    # The sender's person id; empty for a reply filed before replies carried one.
    person: str = ""
    # The name the reply was filed under, which is all an older record has.
    name: str = ""
    received_on: date
    lesson_no: int | None = None


class Reminded(Record):
    """One reminder to one person. Unconfirmed: begun, and may or may not have gone."""

    on: date
    confirmed: bool


class Reminder(Record):
    """What happened when a reminder was asked for."""

    name: str
    allowed: bool
    # Why it was refused; empty when it was allowed.
    reason: str = ""
    sent: bool = False
    subject: str = REMINDER_SUBJECT
    text: str = ""


def reminder_key(person: str, day: date) -> str:
    return f"{REMINDERS_PREFIX}{person}/{day.isoformat()}.json"


def summary_key(day: date) -> str:
    return f"{SUMMARIES_PREFIX}{day.isoformat()}.json"


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word.removesuffix('y') + 'ies'}"


def read_replies(store: ObjectStore, *, strict: bool = False) -> list[Reply]:
    """Every stored reply.

    For the summary, a reply that cannot be read is passed over. With ``strict``, for
    a reminder, it is an error: a reply that was missed could be the very one that
    should hold the reminder back.
    """
    replies: list[Reply] = []
    unread = 0
    for key in store.list(FEEDBACK_PREFIX):
        try:
            record = json.loads(store.read(key) or b"")
            number = record.get("lesson_no")
            replies.append(
                Reply(
                    person=str(record.get("person") or ""),
                    name=str(record.get("from") or "").removesuffix(UNVERIFIED),
                    received_on=date.fromisoformat(record["received_on"]),
                    lesson_no=number if isinstance(number, int) else None,
                )
            )
        except Exception as error:
            logger.warning("a stored reply could not be read (%s)", type(error).__name__)
            unread += 1
    if strict and unread:
        raise FollowupError(
            f"{_plural(unread, 'stored reply')} could not be read, so it is not known "
            "who has replied lately"
        )
    return replies


def read_reminders(store: ObjectStore, *, strict: bool = False) -> dict[str, list[Reminded]]:
    """Every reminder begun, by person id.

    A record that does not plainly say "sent" counts as unconfirmed, which holds a
    further reminder back. With ``strict``, a record whose name cannot be understood
    is an error; otherwise it is passed over.
    """
    found: dict[str, list[Reminded]] = {}
    for key in store.list(REMINDERS_PREFIX):
        try:
            person, _, name = key[len(REMINDERS_PREFIX) :].partition("/")
            day = date.fromisoformat(name.removesuffix(".json"))
            if not person:
                raise ValueError(key)
        except ValueError:
            if strict:
                raise FollowupError(
                    "a record of an earlier reminder could not be read, so it is not "
                    "known who has been reminded lately"
                ) from None
            logger.warning("a reminder record with an unexpected name was passed over")
            continue
        try:
            confirmed = json.loads(store.read(key) or b"").get("state") == "sent"
        except Exception as error:
            if strict and not isinstance(error, (ValueError, AttributeError)):
                raise
            confirmed = False
        found.setdefault(person, []).append(Reminded(on=day, confirmed=confirmed))
    return found


def is_from(reply: Reply, reviewer: Recipient) -> bool:
    """Whether a stored reply is this reviewer's.

    A reply filed before replies carried a person id is matched by the name it was
    filed under, so that an older reply still holds a reminder back.
    """
    if reply.person:
        return reply.person == person_id(reviewer.email)
    return bool(reply.name) and reply.name == reviewer.shown_as


def last_reply_from(replies: Sequence[Reply], reviewer: Recipient) -> date | None:
    return max((r.received_on for r in replies if is_from(r, reviewer)), default=None)


def reminder_refusal(
    last_reply: date | None, reminders: Sequence[Reminded], today: date
) -> str | None:
    """Why a reminder may not go to a reviewer today, or ``None`` if it may.

    ``reminders`` are those already begun for this person. Three rules: not within
    fourteen days of their last reply; no more than two reminders since that reply;
    and not within fourteen days of the last reminder. A reminder that was begun but
    never confirmed as sent counts as one, and the reason says so.
    """
    if last_reply is not None and (today - last_reply).days < QUIET_DAYS:
        return (
            f"they replied on {last_reply.isoformat()}, less than {QUIET_DAYS} days ago; "
            f"one can go from {(last_reply + timedelta(days=QUIET_DAYS)).isoformat()}"
        )
    since_reply = [r for r in reminders if last_reply is None or r.on > last_reply]
    if len(since_reply) >= MAX_REMINDERS:
        return (
            f"{MAX_REMINDERS} reminders have gone without a reply; "
            "no more are sent until they reply"
        )
    recent = [r for r in reminders if (today - r.on).days < QUIET_DAYS]
    if recent:
        latest = max(r.on for r in recent)
        next_day = (latest + timedelta(days=QUIET_DAYS)).isoformat()
        if not all(r.confirmed for r in recent if r.on == latest):
            return (
                f"a reminder was begun on {latest.isoformat()} and never confirmed, so it "
                "may or may not have gone; check before trying again, and none is sent "
                f"before {next_day}"
            )
        return (
            f"a reminder went on {latest.isoformat()}, less than {QUIET_DAYS} days ago; "
            f"another can go from {next_day}"
        )
    return None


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


def build_summary(
    reviewers: Sequence[Recipient],
    replies: Sequence[Reply],
    reminders: Mapping[str, Sequence[Reminded]],
    today: date,
) -> str:
    """The owner's weekly summary as plain text. Names or masked addresses only."""
    first_day = today - timedelta(days=SUMMARY_DAYS - 1)

    def in_week(reply: Reply) -> bool:
        return first_day <= reply.received_on <= today

    lines = [
        f"Replies from your reviewers, {first_day.isoformat()} to {today.isoformat()}.",
        "",
    ]
    for reviewer in reviewers:
        week = [r for r in replies if is_from(r, reviewer) and in_week(r)]
        lines.append(f"{reviewer.shown_as} ({reviewer.role})")
        if week:
            lines.append(f"  {_this_week(week)}")
        else:
            last = last_reply_from(replies, reviewer)
            lines.append(
                f"  No reply this week. Their last reply was on {last.isoformat()}."
                if last
                else "  No reply yet."
            )
            refusal = reminder_refusal(last, reminders.get(person_id(reviewer.email), ()), today)
            lines.append(
                "  A reminder can be sent now."
                if refusal is None
                else f"  A reminder cannot be sent now: {refusal}."
            )
        lines.append("")
    # Older records carry a name and no person id. One whose name is no reviewer's
    # (the owner's own replies among them) cannot be placed.
    unplaced = sum(
        1
        for r in replies
        if not r.person and in_week(r) and not any(is_from(r, who) for who in reviewers)
    )
    if unplaced:
        lines += [
            f"{_plural(unplaced, 'reply')} filed this week "
            f"{'does' if unplaced == 1 else 'do'} not record who sent "
            f"{'it' if unplaced == 1 else 'them'}, and "
            f"{'is' if unplaced == 1 else 'are'} not counted above.",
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
    text = build_summary(reviewers, read_replies(store), read_reminders(store), today)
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

    The stored replies and earlier reminders must all be readable, or nothing is
    sent. The reminder is then claimed in the store before the email goes, created
    only if absent, so neither a retry nor two runs at once can send a second one. If
    the send fails the claim stays, and counts as a reminder that may or may not have
    gone: no other is sent for fourteen days. A dry run sends and records nothing.
    """
    reviewer = find_reviewer(reviewers, who)
    body = text.strip() + "\n"
    if not body.strip():
        raise FollowupError("the reminder text is empty")
    person = person_id(reviewer.email)
    last = last_reply_from(read_replies(store, strict=True), reviewer)
    earlier = read_reminders(store, strict=True).get(person, [])
    refusal = reminder_refusal(last, earlier, today)
    result = Reminder(
        name=reviewer.shown_as, allowed=refusal is None, reason=refusal or "", text=body
    )
    if refusal is not None or dry_run:
        return result
    key = reminder_key(person, today)
    claim = {"state": "sending", "claimed_on": today.isoformat()}
    try:
        store.create(key, json.dumps(claim).encode("utf-8"))
    except AlreadyExists:
        return result.model_copy(
            update={
                "allowed": False,
                "reason": "another run has begun a reminder to them today; "
                "check whether it went before trying again",
            }
        )
    try:
        message_id = mailer_for(reviewer.email).send(subject=REMINDER_SUBJECT, text=body)
    except Exception as error:
        raise ReminderUnconfirmed(
            f"the reminder to {reviewer.shown_as} failed while being sent "
            f"({type(error).__name__}), so it may or may not have gone; check before "
            f"trying again. No other is sent to them for {QUIET_DAYS} days while "
            f"{key} is in the store"
        ) from None
    logger.info("reminder sent to reviewer %s", reviewer.shown_as)
    sent = {"state": "sent", "sent_on": today.isoformat(), "message_id": message_id}
    try:
        store.write(key, json.dumps(sent).encode("utf-8"))
    except Exception as error:  # the note has gone; the claim already prevents a repeat
        logger.warning("the reminder was sent but not marked as sent (%s)", type(error).__name__)
    return result.model_copy(update={"sent": True})
