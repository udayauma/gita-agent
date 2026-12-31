"""The people, besides the learner, who receive each lesson: reviewers.

The list is kept in the private store (``recipients.json``) and never in the
repository, which is public. A reviewer receives the same lesson as the learner on
the same day, with a note inviting feedback, and a welcome once.
"""

import hashlib
import json
import re
from datetime import date
from typing import Literal

from pydantic import Field, field_validator

from gita.deliver.store import ObjectStore
from gita.models import Record

RECIPIENTS_KEY = "recipients.json"
_ADDRESS = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")


class RecipientError(ValueError):
    """The list of recipients cannot be changed as asked."""


def normalise(address: str) -> str:
    cleaned = address.strip().lower()
    if not _ADDRESS.match(cleaned):
        raise RecipientError("that does not look like an email address")
    return cleaned


def person_id(address: str) -> str:
    """A stable name for a person in keys and logs that does not reveal the address."""
    return hashlib.sha256(normalise(address).encode("utf-8")).hexdigest()[:16]


def masked(address: str) -> str:
    """The address with most of the name hidden, for printing."""
    name, _, domain = normalise(address).partition("@")
    return f"{name[:1]}***@{domain}"


class Recipient(Record):
    email: str = Field(min_length=3)
    name: str = ""
    added_on: date
    # What the person is to the service. Reviewers are the only kind so far.
    role: Literal["reviewer"] = "reviewer"

    @field_validator("email")
    @classmethod
    def _clean(cls, value: str) -> str:
        return normalise(value)

    @property
    def shown_as(self) -> str:
        return self.name or masked(self.email)


def read_recipients(store: ObjectStore) -> list[Recipient]:
    data = store.read(RECIPIENTS_KEY)
    if not data:
        return []
    return [Recipient.model_validate(item) for item in json.loads(data)]


def _write(store: ObjectStore, recipients: list[Recipient]) -> None:
    body = json.dumps([r.model_dump(mode="json") for r in recipients], ensure_ascii=False)
    store.write(RECIPIENTS_KEY, body.encode("utf-8"))


def add_recipient(
    store: ObjectStore, address: str, name: str, today: date, *, not_allowed: tuple[str, ...] = ()
) -> Recipient:
    """Register a reviewer. ``not_allowed`` are addresses that must not be added:
    the learner already receives every lesson, and the sender would mail itself."""
    recipient = Recipient(email=normalise(address), name=name.strip(), added_on=today)
    if recipient.email in {normalise(other) for other in not_allowed if other}:
        raise RecipientError("that address already receives or sends the lessons")
    current = read_recipients(store)
    if any(existing.email == recipient.email for existing in current):
        raise RecipientError("that address is already registered")
    _write(store, [*current, recipient])
    return recipient


def remove_recipient(store: ObjectStore, address: str) -> Recipient:
    wanted = normalise(address)
    current = read_recipients(store)
    kept = [r for r in current if r.email != wanted]
    if len(kept) == len(current):
        raise RecipientError("that address is not registered")
    _write(store, kept)
    return next(r for r in current if r.email == wanted)
