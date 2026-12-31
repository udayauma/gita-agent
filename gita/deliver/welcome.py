"""The welcome: one message, sent once, before the learner's lessons make sense cold.

The text is pack content (``welcome.txt``), written once and reviewed by the owner.
Its first line is the subject. A line beginning ``## `` is a heading; everything else
is a paragraph. The store's ``welcome.json`` is claimed before the send, created only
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


def welcome_key_for(person: str) -> str:
    """Where a reviewer's welcome is recorded; ``person`` is their person id."""
    return f"welcome/{person}.json"


HEADING = "## "

WelcomeOutcome = Literal["sent", "already_sent", "unconfirmed", "dry_run"]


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
            parts.append(f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>")
    parts.append("</div>")
    return Rendered(subject=subject, text="\n\n".join(text) + "\n", html="\n".join(parts))


def send_welcome(
    *,
    store: ObjectStore,
    mailer: Mailer,
    rendered: Rendered,
    today: date,
    dry_run: bool = False,
    key: str = WELCOME_KEY,
) -> WelcomeOutcome:
    """Send the welcome at most once. A dry run sends and saves nothing.

    ``key`` is where this person's welcome is recorded; each person has their own.

    The record is claimed before the send, created only if absent, so neither a retry
    nor two runs at once can send a second copy. If the send then fails, the claim
    stays and the outcome of any later run is "unconfirmed": the message may or may
    not have gone, and a person decides. Deleting ``welcome.json`` allows another try.
    """
    existing = store.read(key)
    if existing is not None:
        return _earlier_outcome(existing)
    if dry_run:
        return "dry_run"
    claim = {"state": "sending", "claimed_on": today.isoformat()}
    try:
        store.create(key, json.dumps(claim).encode("utf-8"))
    except AlreadyExists:
        logger.info("another run has claimed the welcome; nothing to do")
        return _earlier_outcome(store.read(key) or b"{}")
    message_id = mailer.send(subject=rendered.subject, text=rendered.text, html=rendered.html)
    sent = {"state": "sent", "sent_on": today.isoformat(), "message_id": message_id}
    try:
        store.write(key, json.dumps(sent).encode("utf-8"))
    except Exception as error:  # the message has gone; the claim already prevents a repeat
        logger.warning("the welcome was sent but not marked as sent (%s)", type(error).__name__)
    return "sent"


def _earlier_outcome(data: bytes) -> WelcomeOutcome:
    try:
        state = json.loads(data).get("state", "sent")
    except (ValueError, AttributeError):
        state = "sending"
    if state == "sent":
        logger.info("the welcome was already sent; nothing to do")
        return "already_sent"
    logger.warning("an earlier run claimed the welcome but did not confirm sending it")
    return "unconfirmed"
