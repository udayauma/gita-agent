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
BANNER_STYLE = "font-size:14px;color:#444;border-bottom:1px solid #ccc;padding-bottom:1em"
NOTE_STYLE = "font-size:14px;color:#444;border-top:1px solid #ccc;padding-top:1em;margin-top:2em"


def with_note(rendered: Rendered, note: str, banner: str = "") -> Rendered:
    """The same message with the reviewer's note at the foot.

    With a ``banner``, that line comes before everything else, in both versions, so a
    reviewer sees at once why the lesson has come to them.
    """
    note = note.strip()
    banner = " ".join(banner.split())
    text = f"{rendered.text.rstrip()}\n\n{RULE}\n{note}\n"
    if banner:
        text = f"{banner}\n{RULE}\n\n{text}"
    page = rendered.html
    if page is not None and banner:
        line = f'<p style="{BANNER_STYLE}">{html.escape(banner)}</p>'
        # Inside the lesson's own outer block, so the line shares its width and type.
        opening, closed, rest = page.partition(">")
        inside = page.lstrip().startswith("<div") and closed
        page = f"{opening}>{line}{rest}" if inside else line + page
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
    banner: str = "",
) -> list[str]:
    """Send each reviewer their welcome, if they have not had it, then the lesson.

    Returns one line for each reviewer who could not be reached. Names are used, or a
    masked address; a full address is never written to the log.
    """
    reviewed = with_note(lesson, note, banner)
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
