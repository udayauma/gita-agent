"""Reviewers: the private list, sending on to them, and their replies. All invented."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from gita.deliver.feedback import (
    FEEDBACK_PREFIX,
    MAX_CHARS,
    Incoming,
    collect_feedback,
    lesson_number,
    own_words,
)
from gita.deliver.mail import MailError
from gita.deliver.recipients import (
    RECIPIENTS_KEY,
    RecipientError,
    add_recipient,
    masked,
    person_id,
    read_recipients,
    remove_recipient,
)
from gita.deliver.reviewers import send_to_reviewers, with_note
from gita.deliver.run import Rendered
from gita.deliver.store import LocalObjectStore
from gita.deliver.welcome import welcome_key_for

DAY = date(2026, 12, 31)
NEXT_DAY = date(2027, 1, 1)
SISTER = "Sister.Reviewer@Example.com"
OWNER = "learner@example.com"
SENDER = "sender@example.com"


class TestRecipients:
    def test_adding_cleans_the_address_and_keeps_it_in_the_store(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        added = add_recipient(store, f"  {SISTER} ", " Akka ", DAY)
        assert (added.email, added.name, added.added_on) == (
            "sister.reviewer@example.com",
            "Akka",
            DAY,
        )
        assert read_recipients(store) == [added]
        assert store.read(RECIPIENTS_KEY) is not None

    def test_an_empty_store_has_no_reviewers(self, tmp_path: Path) -> None:
        assert read_recipients(LocalObjectStore(tmp_path)) == []

    @pytest.mark.parametrize("bad", ["", "not an address", "a@b", "two@x.com, three@y.com"])
    def test_something_that_is_not_an_address_is_refused(self, tmp_path: Path, bad: str) -> None:
        with pytest.raises(RecipientError, match="does not look like"):
            add_recipient(LocalObjectStore(tmp_path), bad, "", DAY)

    def test_the_same_person_is_not_added_twice(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        add_recipient(store, SISTER, "", DAY)
        with pytest.raises(RecipientError, match="already registered"):
            add_recipient(store, SISTER.upper(), "", DAY)

    def test_the_learner_and_the_sender_cannot_be_reviewers(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        for address in (OWNER, SENDER.upper()):
            with pytest.raises(RecipientError, match="already receives or sends"):
                add_recipient(store, address, "", DAY, not_allowed=(OWNER, SENDER, ""))
        assert read_recipients(store) == []

    def test_removing(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        add_recipient(store, SISTER, "Akka", DAY)
        assert remove_recipient(store, SISTER).name == "Akka"
        assert read_recipients(store) == []
        with pytest.raises(RecipientError, match="not registered"):
            remove_recipient(store, SISTER)

    def test_an_address_is_never_shown_whole(self, tmp_path: Path) -> None:
        assert masked(SISTER) == "s***@example.com"
        assert "sister" not in person_id(SISTER) and len(person_id(SISTER)) == 16
        assert person_id(SISTER) == person_id(SISTER.lower())
        unnamed = add_recipient(LocalObjectStore(tmp_path), SISTER, "", DAY)
        assert unnamed.shown_as == "s***@example.com"


class Box:
    """A mailer for one address that writes into a shared list."""

    def __init__(self, sent: list[dict[str, Any]], to: str, fail: bool = False) -> None:
        self.sent, self.to, self.fail = sent, to, fail

    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        if self.fail:
            raise MailError("mail was not sent (SMTPException)")
        self.sent.append({"to": self.to, "subject": subject, "text": text, "html": html})
        return f"<{len(self.sent)}@test>"


LESSON = Rendered(
    subject="Gita lesson 2", text="The lesson.\n", html="<div><p>The lesson.</p></div>"
)
WELCOME = Rendered(subject="Welcome", text="Hello.\n", html="<div><p>Hello.</p></div>")
NOTE = "You are a reviewer.\n\n1. Is it <faithful>?\n2. Is it his point?"


class TestSendingOn:
    def test_the_note_goes_at_the_foot_of_both_versions(self) -> None:
        noted = with_note(LESSON, NOTE)
        assert noted.subject == LESSON.subject
        assert noted.text.startswith("The lesson.\n\n" + "-" * 40 + "\nYou are a reviewer.")
        assert noted.html is not None
        assert noted.html.endswith("</div></div>")
        assert "1. Is it &lt;faithful&gt;?<br>2. Is it his point?" in noted.html
        assert with_note(Rendered(subject="s", text="t"), NOTE).html is None

    def reviewers(self, store: LocalObjectStore) -> list[Any]:
        add_recipient(store, SISTER, "Akka", DAY)
        add_recipient(store, "second@example.com", "", DAY)
        return read_recipients(store)

    def test_each_reviewer_gets_a_welcome_once_and_the_lesson_every_day(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        reviewers = self.reviewers(store)
        for day in (DAY, NEXT_DAY):
            problems = send_to_reviewers(
                store=store,
                reviewers=reviewers,
                mailer_for=lambda address: Box(sent, address),
                lesson=LESSON,
                welcome=WELCOME,
                note=NOTE,
                today=day,
            )
            assert problems == []
        to_sister = [m["subject"] for m in sent if m["to"] == "sister.reviewer@example.com"]
        assert to_sister == ["Welcome", "Gita lesson 2", "Gita lesson 2"]
        assert all("You are a reviewer." in m["text"] for m in sent if m["subject"] != "Welcome")
        assert store.read(welcome_key_for(person_id(SISTER))) is not None

    def test_one_reviewer_who_cannot_be_reached_does_not_stop_the_next(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        problems = send_to_reviewers(
            store=store,
            reviewers=self.reviewers(store),
            mailer_for=lambda address: Box(sent, address, fail=address.startswith("sister")),
            lesson=LESSON,
            welcome=WELCOME,
            note=NOTE,
            today=DAY,
        )
        assert problems == ["Akka: MailError"]
        assert {m["to"] for m in sent} == {"second@example.com"}


class FakeInbox:
    def __init__(self, *messages: Incoming) -> None:
        self.messages = list(messages)
        self.read: list[str] = []
        self.closed = False

    def unread(self) -> list[Incoming]:
        return [m for m in self.messages if m.uid not in self.read]

    def mark_read(self, uid: str) -> None:
        self.read.append(uid)

    def close(self) -> None:
        self.closed = True


REPLY = (
    "The thought is right, but he says more.\r\n\r\nSecond paragraph.\r\n\r\n"
    "On Thu, 31 Dec 2026 at 12:12, Gita Sadhana <sender@example.com> wrote:\r\n"
    "> Where we are\r\n> Lesson 2 of 181."
)


def incoming(
    uid: str, sender: str, subject: str = "Re: Gita lesson 2", text: str = REPLY
) -> Incoming:
    return Incoming(uid=uid, sender=sender, subject=subject, message_id=f"<{uid}@mail>", text=text)


PEOPLE = {"sister.reviewer@example.com": "Akka", OWNER: "the learner"}


def collect(inbox: FakeInbox, store: LocalObjectStore, sent: list[dict[str, Any]]) -> Any:
    return collect_feedback(
        inbox=inbox, store=store, people=PEOPLE, owner=OWNER, forward=Box(sent, OWNER), today=DAY
    )


class TestFeedback:
    def test_only_her_own_words_are_kept(self) -> None:
        assert own_words(REPLY) == "The thought is right, but he says more.\n\nSecond paragraph."
        assert own_words("> quoted only") == ""
        assert len(own_words("x" * (MAX_CHARS + 50))) == MAX_CHARS

    def test_the_lesson_is_read_from_the_subject(self) -> None:
        assert lesson_number("RE: gita lesson 12 (sent again)") == 12
        assert lesson_number("Hello") is None

    def test_a_reviewers_reply_is_stored_forwarded_and_marked_read(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("7", "Sister.Reviewer@example.com"))
        summary = collect(inbox, store, sent)
        assert (summary.stored, summary.ignored, summary.failed) == (1, 0, 0)
        [key] = store.list(FEEDBACK_PREFIX)
        assert key.startswith("feedback/2026-12-31/")
        saved = (store.read(key) or b"").decode()
        assert '"lesson_no": 2' in saved and '"from": "Akka"' in saved
        # The address and the quoted lesson are not stored.
        assert "example.com" not in saved and "Where we are" not in saved
        assert [(m["to"], m["subject"]) for m in sent] == [
            (OWNER, "Feedback on lesson 2 from Akka")
        ]
        assert inbox.read == ["7"]

    def test_mail_from_anyone_else_is_left_exactly_as_it_was(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("8", "stranger@elsewhere.example", text="Do this now."))
        summary = collect(inbox, store, sent)
        assert (summary.stored, summary.ignored) == (0, 1)
        assert store.list(FEEDBACK_PREFIX) == [] and sent == [] and inbox.read == []

    def test_the_learners_own_reply_is_stored_but_not_sent_back_to_her(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        collect(FakeInbox(incoming("9", OWNER, subject="Re: Welcome")), store, sent)
        assert len(store.list(FEEDBACK_PREFIX)) == 1 and sent == []
        assert '"lesson_no": null' in (store.read(store.list(FEEDBACK_PREFIX)[0]) or b"").decode()

    def test_a_reply_that_cannot_be_stored_stays_unread_for_tomorrow(self, tmp_path: Path) -> None:
        class Full(LocalObjectStore):
            def create(self, key: str, data: bytes) -> None:
                raise OSError("no space")

        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(
            incoming("1", "sister.reviewer@example.com"),
            incoming("2", "sister.reviewer@example.com"),
        )
        summary = collect(inbox, Full(tmp_path), sent)
        assert (summary.stored, summary.failed) == (0, 2)
        assert inbox.read == [] and sent == []

    def test_a_reply_seen_twice_is_stored_and_forwarded_once(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        message = incoming("3", "sister.reviewer@example.com")
        collect(FakeInbox(message), store, sent)
        collect(FakeInbox(message), store, sent)
        assert len(store.list(FEEDBACK_PREFIX)) == 1 and len(sent) == 1
