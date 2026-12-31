"""Sending the day's lesson on to reviewers, after the learner has it.

The learner's lesson is the one that counts: it is sent and recorded first, and
nothing here can undo or repeat it. Each reviewer is then tried once. One who cannot
be reached is reported to the operator and does not hold up the others.
"""

import html
import logging
from collections.abc import Callable, Sequence
from datetime import date

from gita.deliver.mail import Mailer
from gita.deliver.recipients import Recipient, person_id
from gita.deliver.run import Rendered
from gita.deliver.store import ObjectStore
from gita.deliver.welcome import send_welcome, welcome_key_for

logger = logging.getLogger(__name__)

RULE = "-" * 40
NOTE_STYLE = "font-size:14px;color:#444;border-top:1px solid #ccc;padding-top:1em;margin-top:2em"


def with_note(rendered: Rendered, note: str) -> Rendered:
    """The same message with the reviewer's note at the foot."""
    note = note.strip()
    text = f"{rendered.text.rstrip()}\n\n{RULE}\n{note}\n"
    page = rendered.html
    if page is not None:
        paragraphs = "".join(
            f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>"
            for block in note.split("\n\n")
            if block.strip()
        )
        block = f'<div style="{NOTE_STYLE}">{paragraphs}</div>'
        head, closing, tail = page.rpartition("</div>")
        page = f"{head}{block}{closing}{tail}" if closing else page + block
    return Rendered(subject=rendered.subject, text=text, html=page)


def send_to_reviewers(
    *,
    store: ObjectStore,
    reviewers: Sequence[Recipient],
    mailer_for: Callable[[str], Mailer],
    lesson: Rendered,
    welcome: Rendered,
    note: str,
    today: date,
) -> list[str]:
    """Send each reviewer their welcome, if they have not had it, then the lesson.

    Returns one line for each reviewer who could not be reached. Names are used, or a
    masked address; a full address is never written to the log.
    """
    reviewed = with_note(lesson, note)
    problems: list[str] = []
    for reviewer in reviewers:
        try:
            mailer = mailer_for(reviewer.email)
            outcome = send_welcome(
                store=store,
                mailer=mailer,
                rendered=welcome,
                today=today,
                key=welcome_key_for(person_id(reviewer.email)),
            )
            if outcome == "unconfirmed":
                logger.warning("%s: an earlier welcome was never confirmed", reviewer.shown_as)
            mailer.send(subject=reviewed.subject, text=reviewed.text, html=reviewed.html)
            logger.info("lesson sent to reviewer %s", reviewer.shown_as)
        except Exception as error:  # one reviewer must not stop the next
            logger.warning(
                "reviewer %s was not reached (%s)", reviewer.shown_as, type(error).__name__
            )
            problems.append(f"{reviewer.shown_as}: {type(error).__name__}")
    return problems
