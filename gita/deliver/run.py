"""The once-a-day run: send the next lesson exactly once, or say why not.

Order of operations (docs/mvp_spec.md section 6.3):

1. reconcile the state with the lesson records;
2. if a lesson was already recorded for today, stop;
3. compose the next lesson, moving past any stretch that holds no teaching;
4. send it;
5. record it (create-if-absent), then advance the state.

Nothing advances unless the send succeeded (M-2). Any failure is reported to the
operator by email the same day, and the run ends with an error (M-3).
"""

import logging
from collections.abc import Callable
from datetime import date
from typing import Literal

from pydantic import Field

from gita.deliver.mail import Mailer
from gita.deliver.store import AlreadyExists, LessonStore
from gita.models import LearnerState, LessonRecord, Record

logger = logging.getLogger(__name__)

# How many stretches with no teaching a single run will step past before giving up.
# More than this in a row means something is wrong with the sequence or the corpus.
MAX_SKIPS = 5

Outcome = Literal["sent", "already_sent", "finished", "dry_run"]


class DeliveryResult(Record):
    outcome: Outcome
    lesson_no: int | None = None
    skipped: tuple[int, ...] = ()
    message_id: str = ""


class DeliveryError(RuntimeError):
    """The run could not send today's lesson. The operator has been told if possible."""


class Rendered(Record):
    subject: str = Field(min_length=1)
    text: str = Field(min_length=1)
    html: str | None = None


def notify_failure(mailer: Mailer, day: date, problem: str, *, sent: bool = False) -> None:
    """Tell the operator, without ever letting the notice itself hide the failure.

    ``sent`` says whether the lesson itself went out before things went wrong, so the
    notice never claims a lesson was not sent when it was.
    """
    if sent:
        subject = f"Gita lesson sent on {day.isoformat()} but not recorded"
        body = (
            "Today's lesson WAS sent, but saving that fact failed.\n\n"
            f"Reason: {problem}\n\n"
            "Do not run the job again today, or the same lesson may be sent twice. "
            "If the lesson record was saved, tomorrow's run repairs your position by "
            "itself; if it was not, tomorrow's run will repeat today's lesson."
        )
    else:
        subject = f"Gita lesson not sent on {day.isoformat()}"
        body = (
            f"Today's lesson was not sent.\n\nReason: {problem}\n\n"
            "Your position has not moved. The next run will try the same lesson again."
        )
    try:
        mailer.send(subject=subject, text=body)
    except Exception:  # the original failure is what matters; it is raised by the caller
        logger.error("the failure notice could not be sent either")


def deliver_once(
    *,
    today: date,
    store: LessonStore,
    total_lessons: int,
    compose: Callable[[int, date], LessonRecord | None],
    render: Callable[[LessonRecord], Rendered],
    mailer: Mailer,
    dry_run: bool = False,
) -> DeliveryResult:
    """Send today's lesson if it has not been sent. ``compose`` returns ``None`` to skip."""
    try:
        # A dry run works from the repaired position too, without saving the repair,
        # so what it previews is what a real run would send.
        state = store.reconciled_state(save=not dry_run)
        if store.lesson_for(today) is not None:
            logger.info("a lesson is already recorded for %s; nothing to do", today)
            return DeliveryResult(outcome="already_sent")

        number = state.next_lesson_no
        skipped: list[int] = []
        record: LessonRecord | None = None
        while record is None:
            if number > total_lessons:
                logger.info("the sequence is finished")
                return DeliveryResult(outcome="finished", skipped=tuple(skipped))
            if len(skipped) > MAX_SKIPS:
                raise DeliveryError(
                    f"lessons {skipped[0]} to {skipped[-1]} all hold no teaching; stopping"
                )
            record = compose(number, today)
            if record is None:
                logger.info("lesson %d holds no teaching; moving to the next", number)
                skipped.append(number)
                number += 1
        if record.lesson_no != number or record.lesson_date != today:
            raise DeliveryError("the composed lesson is not the one that was asked for")

        rendered = render(record)
        if dry_run:
            return DeliveryResult(outcome="dry_run", lesson_no=number, skipped=tuple(skipped))
        message_id = mailer.send(subject=rendered.subject, text=rendered.text, html=rendered.html)
    except Exception as error:
        problem = f"{type(error).__name__}: {error}"
        logger.error("delivery failed: %s", type(error).__name__)
        if not dry_run:
            notify_failure(mailer, today, problem)
        if isinstance(error, DeliveryError):
            raise
        raise DeliveryError(problem) from error

    # The lesson has gone out. From here a failure must not cause a second send, and
    # must be reported as "sent but not recorded", never as "not sent".
    try:
        try:
            store.record_lesson(record)
        except AlreadyExists:
            logger.warning("a record for %s appeared during the run; leaving it as it is", today)
        store.write_state(LearnerState(next_lesson_no=number + 1, last_sent_date=today))
    except Exception as error:
        problem = f"{type(error).__name__}: {error}"
        logger.error("lesson %d was sent but saving failed: %s", number, type(error).__name__)
        notify_failure(mailer, today, problem, sent=True)
        raise DeliveryError(f"lesson {number} was sent but not recorded: {problem}") from error
    logger.info("lesson %d sent and recorded", number)
    return DeliveryResult(
        outcome="sent", lesson_no=number, skipped=tuple(skipped), message_id=message_id
    )
