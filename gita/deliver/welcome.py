"""The welcome: one message, sent once, before the learner's lessons make sense cold.

The text is pack content (``welcome.txt``), written once and reviewed by the owner.
Its first line is the subject. A line beginning ``## `` is a heading; everything else
is a paragraph. Sending is recorded in the store under ``welcome.json``, created only
if absent, so the welcome is never sent twice.
"""

import html
import json
import logging
from datetime import date
from typing import Literal

from gita.compose.render import HEADING_STYLE
from gita.deliver.mail import Mailer
from gita.deliver.run import Rendered
from gita.deliver.store import AlreadyExists, ObjectStore

logger = logging.getLogger(__name__)

WELCOME_KEY = "welcome.json"
HEADING = "## "

WelcomeOutcome = Literal["sent", "already_sent", "dry_run"]


class WelcomeError(ValueError):
    """The welcome text cannot be used as it stands."""


def render_welcome(template: str, **values: str) -> Rendered:
    """The welcome as a subject, plain text and a simple HTML email."""
    try:
        filled = template.format(**values)
    except (KeyError, IndexError) as error:
        raise WelcomeError(f"the welcome text names a value that is not set: {error}") from error
    blocks = [block.strip() for block in filled.strip().split("\n\n") if block.strip()]
    if len(blocks) < 2:
        raise WelcomeError("the welcome text needs a subject line and at least one paragraph")
    subject, body = blocks[0], blocks[1:]
    text: list[str] = []
    parts = [
        '<div style="max-width:36em;margin:0 auto;font-family:Georgia,serif;'
        'font-size:17px;line-height:1.55;color:#222">'
    ]
    for block in body:
        if block.startswith(HEADING):
            heading = block[len(HEADING) :].strip()
            text.append(f"{heading}\n{'=' * len(heading)}")
            parts.append(f'<h2 style="{HEADING_STYLE}">{html.escape(heading)}</h2>')
        else:
            text.append(block)
            parts.append(f"<p>{html.escape(block)}</p>")
    parts.append("</div>")
    return Rendered(subject=subject, text="\n\n".join(text) + "\n", html="\n".join(parts))


def send_welcome(
    *,
    store: ObjectStore,
    mailer: Mailer,
    rendered: Rendered,
    today: date,
    dry_run: bool = False,
) -> WelcomeOutcome:
    """Send the welcome unless it has been sent. A dry run sends and saves nothing."""
    if store.read(WELCOME_KEY) is not None:
        logger.info("the welcome was already sent; nothing to do")
        return "already_sent"
    if dry_run:
        return "dry_run"
    message_id = mailer.send(subject=rendered.subject, text=rendered.text, html=rendered.html)
    record = {"sent_on": today.isoformat(), "message_id": message_id}
    try:
        store.create(WELCOME_KEY, json.dumps(record).encode("utf-8"))
    except AlreadyExists:
        logger.warning("a welcome record appeared during the run; leaving it as it is")
    return "sent"
