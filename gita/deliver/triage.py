"""Reading stored feedback, and marking a reply as dealt with.

Replies are filed by ``gita.deliver.feedback``. This is for whoever works on the
service: it lists the replies, each beside the thought and the question that were
sent in that lesson, and records that one has been dealt with and how. Nothing here
changes a lesson, a prompt or a setting (M-20).
"""

import json
import logging
from datetime import date

from gita.deliver.feedback import FEEDBACK_PREFIX
from gita.deliver.store import ObjectStore
from gita.models import LessonRecord, Record

logger = logging.getLogger(__name__)

LESSONS_PREFIX = "lessons/"
# Kept apart from the replies, which the collector may be rewriting at the same moment.
HANDLED_PREFIX = "handled/"


class TriageError(ValueError):
    """What was asked cannot be done, for a reason a person can read."""


class Filed(Record):
    """One stored reply, with its words."""

    key: str
    received_on: date
    # The name it was filed under: never an address.
    sender: str
    lesson_no: int | None = None
    parts: tuple[str, ...] = ()
    # poor, okay, good or really good, when the reply gave one face; else empty.
    rating: str = ""
    text: str = ""
    handled_on: date | None = None
    handled_note: str = ""

    @property
    def short(self) -> str:
        """The name to give when marking this reply as dealt with."""
        return self.key.removeprefix(FEEDBACK_PREFIX).removesuffix(".json")[:8]


def handled_key(key: str) -> str:
    return HANDLED_PREFIX + key.removeprefix(FEEDBACK_PREFIX)


def read_filed(store: ObjectStore) -> tuple[list[Filed], int]:
    """Every stored reply, oldest first, and how many could not be read."""
    filed: list[Filed] = []
    unreadable = 0
    for key in store.list(FEEDBACK_PREFIX):
        try:
            record = json.loads(store.read(key) or b"")
            number = record.get("lesson_no")
            marker = json.loads(store.read(handled_key(key)) or b"{}")
            handled = marker.get("handled_on")
            filed.append(
                Filed(
                    key=key,
                    received_on=date.fromisoformat(record["received_on"]),
                    sender=str(record.get("from") or ""),
                    lesson_no=number if isinstance(number, int) else None,
                    parts=tuple(str(p) for p in record.get("parts") or ()),
                    rating=str(record.get("rating") or ""),
                    text=str(record.get("text") or ""),
                    handled_on=date.fromisoformat(handled) if handled else None,
                    handled_note=str(marker.get("handled_note") or ""),
                )
            )
        except Exception as error:
            logger.warning("a stored reply could not be read (%s)", type(error).__name__)
            unreadable += 1
    return sorted(filed, key=lambda f: (f.received_on, f.key)), unreadable


def sent_lessons(store: ObjectStore) -> dict[int, LessonRecord]:
    """The lessons sent so far, by number. One that cannot be read is passed over."""
    lessons: dict[int, LessonRecord] = {}
    for key in store.list(LESSONS_PREFIX):
        try:
            record = LessonRecord.model_validate_json(store.read(key) or b"")
        except Exception as error:
            logger.warning("a lesson record could not be read (%s)", type(error).__name__)
            continue
        lessons[record.lesson_no] = record
    return lessons


def describe(reply: Filed, lessons: dict[int, LessonRecord]) -> str:
    """One reply as text, beside what the lesson said in the parts it may be about."""
    about = f"lesson {reply.lesson_no}" if reply.lesson_no else "no particular lesson"
    if reply.parts:
        about += ", " + " and ".join(reply.parts)
    state = (
        f"dealt with on {reply.handled_on.isoformat()}: {reply.handled_note}"
        if reply.handled_on
        else "new"
    )
    lines = [
        f"[{reply.short}] {reply.received_on.isoformat()} from {reply.sender} ({state})",
        f"  About: {about}",
    ]
    if reply.rating:
        lines.append(f"  Rating: {reply.rating}")
    lesson = lessons.get(reply.lesson_no) if reply.lesson_no else None
    if lesson is not None:
        if lesson.thought:
            lines.append(f"  Thought sent:  {lesson.thought}")
        lines.append(f"  Question sent: {lesson.question}")
    lines.append("  Reply:")
    lines.extend(f"    {line}" for line in (reply.text or "(no text of its own)").split("\n"))
    return "\n".join(lines)


def mark_handled(store: ObjectStore, short: str, note: str, today: date) -> Filed:
    """Record that a reply has been dealt with, and how.

    The reply itself is not rewritten: the marker is its own object, so that a
    collection run going on at the same moment cannot undo it.
    """
    wanted = short.strip().lower()
    note = " ".join(note.split())
    if len(wanted) < 6:
        raise TriageError("give at least the first six characters of the reply's name")
    if not note:
        raise TriageError("say in a few words what was done about it")
    replies, _ = read_filed(store)
    matches = [r for r in replies if r.key.removeprefix(FEEDBACK_PREFIX).startswith(wanted)]
    if len(matches) != 1:
        raise TriageError(
            f"no stored reply is named {short!r}"
            if not matches
            else f"more than one stored reply starts with {short!r}"
        )
    reply = matches[0]
    marker = {"handled_on": today.isoformat(), "handled_note": note[:500]}
    store.write(handled_key(reply.key), json.dumps(marker, ensure_ascii=False).encode("utf-8"))
    return reply.model_copy(update={"handled_on": today, "handled_note": note[:500]})
