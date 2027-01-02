"""Reviewers: the private list, sending on to them, and their replies. All invented."""

import imaplib
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from gita.deliver.feedback import (
    BUDGET_S,
    FEEDBACK_PREFIX,
    MAX_BYTES,
    MAX_CHARS,
    MAX_FILED,
    RATING_FACES,
    TOO_LARGE,
    ImapInbox,
    Incoming,
    MailboxError,
    collect_feedback,
    feedback_key,
    html_to_text,
    lesson_number,
    own_words,
    parts_named,
    rating_given,
    sender_is_verified,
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
    def __init__(self, *messages: Incoming, bodies: dict[str, str] | None = None) -> None:
        self.messages = list(messages)
        self.bodies = bodies or {}
        self.read: list[str] = []
        self.fetched: list[str] = []
        self.fail_marking = False

    def unread(self) -> list[Incoming]:
        return [m for m in self.messages if m.uid not in self.read]

    def text(self, uid: str) -> str:
        self.fetched.append(uid)
        return self.bodies.get(uid, REPLY)

    def mark_read(self, uid: str) -> None:
        if self.fail_marking:
            raise MailboxError("the mailbox would not mark a message as read")
        self.read.append(uid)

    def close(self) -> None:
        pass


REPLY = (
    "The thought is right, but he says more.\r\n\r\nSecond paragraph.\r\n\r\n"
    "On Thu, 31 Dec 2026 at 12:12, Gita Sadhana <sender@example.com> wrote:\r\n"
    "> Where we are\r\n> Lesson 2 of 181."
)
REVIEWER = "sister.reviewer@example.com"


def incoming(
    uid: str,
    sender: str = REVIEWER,
    subject: str = "Re: Gita lesson 2",
    verified: bool = True,
    size: int = 900,
) -> Incoming:
    return Incoming(
        uid=uid,
        sender=sender,
        subject=subject,
        message_id=f"<{uid}@mail>",
        size=size,
        verified=verified,
    )


PEOPLE = {REVIEWER: "Akka", OWNER: "the learner"}


def collect(
    inbox: FakeInbox,
    store: LocalObjectStore,
    sent: list[dict[str, Any]],
    day: date = DAY,
    fail_notify: bool = False,
    clock: Any = None,
) -> Any:
    return collect_feedback(
        inbox=inbox,
        store=store,
        people=PEOPLE,
        owner=OWNER,
        notify=Box(sent, OWNER, fail=fail_notify),
        today=day,
        **({"clock": clock} if clock else {}),
    )


def saved(store: LocalObjectStore) -> list[str]:
    return [(store.read(key) or b"").decode() for key in store.list(FEEDBACK_PREFIX)]


class TestFeedback:
    def test_only_her_own_words_are_kept(self) -> None:
        assert own_words(REPLY) == "The thought is right, but he says more.\n\nSecond paragraph."
        assert own_words("> quoted only") == ""
        assert len(own_words("x" * (MAX_CHARS + 50))) == MAX_CHARS

    def test_the_lesson_is_read_from_the_subject(self) -> None:
        assert lesson_number("RE: gita lesson 12 (sent again)") == 12
        assert lesson_number("Hello") is None

    def test_a_message_has_one_key_whatever_the_day(self) -> None:
        assert feedback_key("<a@mail>", "5") == feedback_key(" <a@mail> ", "9")
        assert feedback_key("", "5") != feedback_key("", "6")
        assert feedback_key("<a@mail>", "5").startswith(FEEDBACK_PREFIX)

    def test_a_reviewers_reply_is_stored_and_marked_read_and_nothing_is_sent(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("7", "Sister.Reviewer@example.com"))
        summary = collect(inbox, store, sent)
        assert (summary.stored, summary.ignored, summary.failed) == (1, 0, 0)
        [record] = saved(store)
        assert '"lesson_no": 2' in record and '"from": "Akka"' in record
        assert '"received_on": "2026-12-31"' in record
        # The address and the quoted lesson are not stored.
        assert "example.com" not in record and "Where we are" not in record
        # Nothing is sent to the owner or to the reviewer (owner, 2027-01-02).
        assert sent == [] and inbox.read == ["7"]

    def test_mail_from_anyone_else_is_never_opened_or_changed(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("8", "stranger@elsewhere.example"))
        summary = collect(inbox, store, sent)
        assert (summary.stored, summary.ignored) == (0, 1)
        assert saved(store) == [] and sent == [] and inbox.read == [] and inbox.fetched == []

    def test_strangers_mail_does_not_crowd_out_a_reviewers_reply(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        strangers = [incoming(str(n), "stranger@elsewhere.example") for n in range(100, 100 + 200)]
        inbox = FakeInbox(*strangers, incoming("7"))
        summary = collect(inbox, store, sent)
        assert (summary.stored, summary.ignored, summary.left_for_later) == (1, 200, 0)

    def test_more_replies_than_one_morning_allows_wait_for_the_next(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(*[incoming(str(n)) for n in range(MAX_FILED + 3)])
        summary = collect(inbox, store, sent)
        assert (summary.stored, summary.left_for_later) == (MAX_FILED, 3)

    def test_collection_stops_when_its_time_is_up(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        ticks = iter([0.0, 1.0, BUDGET_S + 1.0, BUDGET_S + 2.0])
        inbox = FakeInbox(incoming("1"), incoming("2"), incoming("3"))
        summary = collect(inbox, store, sent, clock=lambda: next(ticks))
        assert (summary.stored, summary.left_for_later) == (1, 2)

    def test_a_sender_the_mail_server_did_not_confirm_is_labelled(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        collect(FakeInbox(incoming("7", verified=False)), store, sent)
        assert '"from": "Akka (sender not verified)"' in saved(store)[0]
        assert '"sender_verified": false' in saved(store)[0]

    def test_a_very_large_message_is_filed_without_being_downloaded(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("7", size=MAX_BYTES + 1))
        collect(inbox, store, sent)
        assert inbox.fetched == [] and sent == []
        assert TOO_LARGE in saved(store)[0]

    def test_the_learners_own_reply_is_stored_and_acknowledged_not_forwarded(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("9", OWNER, subject="Re: Welcome"))
        collect(inbox, store, sent)
        assert inbox.read == ["9"]
        assert '"lesson_no": null' in saved(store)[0]
        (note,) = sent
        assert note["to"] == OWNER and note["subject"] == "Received: your note on a Gita lesson"
        assert "Filed against: no particular lesson, the thought." in note["text"]
        assert "The thought is right, but he says more." in note["text"]
        assert "Nothing changes by itself." in note["text"]

    def test_the_acknowledgement_names_the_lesson_and_the_part(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        body = "The quality of the question under Mananam is poor."
        inbox = FakeInbox(incoming("9", OWNER, subject="Re: Gita lesson 3"), bodies={"9": body})
        collect(inbox, store, sent)
        (note,) = sent
        assert note["subject"] == "Received: your note on Gita lesson 3"
        assert "Filed against: lesson 3, the question." in note["text"]
        assert '"parts": ["the question"]' in saved(store)[0]
        assert '"acknowledged": true' in saved(store)[0]

    def test_an_acknowledgement_is_sent_once_even_when_marking_read_fails(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("9", OWNER))
        inbox.fail_marking = True
        assert collect(inbox, store, sent).failed == 1
        inbox.fail_marking = False
        assert collect(inbox, store, sent, day=NEXT_DAY).stored == 1
        assert len(sent) == 1 and len(saved(store)) == 1

    def test_an_acknowledgement_that_fails_is_never_sent_a_second_time(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("9", OWNER))
        assert collect(inbox, store, sent, fail_notify=True).failed == 1
        assert inbox.read == [] and '"acknowledged": "sending"' in saved(store)[0]
        # It may have gone, so the next run files the reply and does not send again.
        later = collect(inbox, store, sent)
        assert (later.stored, later.unconfirmed) == (1, 1)
        assert sent == [] and inbox.read == ["9"]

    def test_an_acknowledgement_sent_but_not_recorded_is_not_repeated(self, tmp_path: Path) -> None:
        class FailsAfterTheClaim(LocalObjectStore):
            writes = 0

            def write(self, key: str, data: bytes) -> None:
                type(self).writes += 1
                if type(self).writes == 2:
                    raise OSError("the store is not answering")
                super().write(key, data)

        store = FailsAfterTheClaim(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("9", OWNER))
        assert collect(inbox, store, sent).failed == 1
        assert len(sent) == 1 and inbox.read == []
        assert collect(inbox, store, sent).unconfirmed == 1
        assert len(sent) == 1 and inbox.read == ["9"]

    def test_an_unconfirmed_sender_is_said_so_in_the_acknowledgement(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        collect(FakeInbox(incoming("9", OWNER, verified=False)), store, sent)
        assert "could not confirm that this message came from your address" in sent[0]["text"]

    def test_a_reviewers_reply_is_never_acknowledged_to_them(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        collect(FakeInbox(incoming("1")), store, sent)
        assert sent == []

    @pytest.mark.parametrize(
        ("words", "parts"),
        [
            ("The question under Mananam is poor", ["the question"]),
            ("Mananam felt thin today", ["Mananam"]),
            ("The thought and the QUESTION.", ["the question", "the thought"]),
            ("Wrong verse, and the link is dead", ["the verse", "the link"]),
            ("I am questioning nothing", []),
            ("Lovely.", []),
        ],
    )
    @pytest.mark.parametrize(
        ("words", "rating"),
        [
            ("😞\nThe question made no sense.", "poor"),
            ("😐", "okay"),
            ("Lovely 🙂", "good"),
            ("😀 really good", "really good"),
            ("😃😃", "really good"),
            ("No face at all, just good words.", None),
            ("😞 poor     😐 okay     🙂 good     😀 really good", None),
        ],
    )
    def test_a_reply_is_rated_by_its_one_face(self, words: str, rating: str | None) -> None:
        assert rating_given(words) == rating

    def test_the_rating_is_stored_with_the_reply(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        collect(FakeInbox(incoming("1"), bodies={"1": "🙂\nClear today."}), store, [])
        assert '"rating": "good"' in saved(store)[0]
        collect(FakeInbox(incoming("2")), store, [])
        assert sum('"rating": null' in r for r in saved(store)) == 1

    def test_the_note_sent_to_reviewers_offers_every_face_that_is_counted(self) -> None:
        note = Path("packs/chaganti-gita-telugu/reviewer_note.txt").read_text(encoding="utf-8")
        for name, faces in RATING_FACES:
            assert f"{faces[0]} {name}" in note

    def test_the_parts_a_reply_names(self, words: str, parts: list[str]) -> None:
        assert parts_named(words) == parts

    def test_a_reply_that_cannot_be_stored_stays_unread_for_tomorrow(self, tmp_path: Path) -> None:
        class Full(LocalObjectStore):
            def create(self, key: str, data: bytes) -> None:
                raise OSError("no space")

        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("1"), incoming("2"))
        summary = collect(inbox, Full(tmp_path), sent)
        assert (summary.stored, summary.failed) == (0, 2)
        assert inbox.read == [] and sent == []

    def test_a_reply_that_could_not_be_marked_read_is_stored_only_once(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        inbox = FakeInbox(incoming("3"))
        inbox.fail_marking = True
        assert collect(inbox, store, sent).failed == 1
        inbox.fail_marking = False
        collect(inbox, store, sent, day=NEXT_DAY)
        assert sent == [] and len(saved(store)) == 1 and inbox.read == ["3"]
        assert '"received_on": "2026-12-31"' in saved(store)[0]


class TestReadingAReply:
    def test_gmails_own_check_decides_whether_the_sender_is_confirmed(self) -> None:
        assert sender_is_verified("mx.google.com;\n dkim=pass header.i=@x; spf=pass; dmarc=pass")
        assert sender_is_verified("mx.google.com; dkim=pass; spf=pass")
        assert not sender_is_verified("mx.google.com; dkim=fail; spf=pass; dmarc=fail")
        # A header the sender wrote themselves proves nothing.
        assert not sender_is_verified("mail.elsewhere.example; dmarc=pass")
        assert not sender_is_verified("")

    def test_an_html_reply_becomes_plain_words_without_what_it_quotes(self) -> None:
        page = (
            "<html><head><style>p{color:red}</style></head><body>"
            "<div>The thought is right &amp; clear.<br>He says more.</div>"
            "<p>Second paragraph.</p>"
            '<div class="gmail_quote">On Thu, someone wrote:<blockquote>Where we are</blockquote>'
            "</div></body></html>"
        )
        assert html_to_text(page) == (
            "The thought is right & clear.\nHe says more.\n\nSecond paragraph."
        )
        assert html_to_text("<p>Mine</p><blockquote>Quoted</blockquote><p>Also mine</p>") == (
            "Mine\n\nAlso mine"
        )


def raw_message(body: str, subtype: str = "plain") -> bytes:
    from email.message import EmailMessage

    message = EmailMessage()
    message["From"] = "Akka <Sister.Reviewer@Example.com>"
    message["Subject"] = "Re: Gita lesson 2"
    message["Message-ID"] = "<reply-1@mail>"
    message.set_content(body, subtype=subtype)
    return message.as_bytes()


HEADERS = (
    b"Authentication-Results: mx.google.com; dkim=pass; spf=pass; dmarc=pass\r\n"
    b"Authentication-Results: forged.example; dmarc=pass\r\n"
    b"From: Akka <Sister.Reviewer@Example.com>\r\n"
    b"Subject: Re: Gita lesson 2\r\n"
    b"Message-ID: <reply-1@mail>\r\n\r\n"
)


class FakeImap:
    """Answers the few IMAP commands the reader uses; signs in nowhere."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.commands: list[tuple[Any, ...]] = []
        self.refuse: set[str] = set()
        self.unseen = b"4 11"
        self.body = raw_message("Her words.\n")
        self.closed = False

    def login(self, address: str, password: str) -> tuple[str, list[Any]]:
        if "login" in self.refuse:
            raise imaplib.IMAP4.error("bad credentials: app-password")
        return "OK", []

    def select(self, box: str) -> tuple[str, list[Any]]:
        return ("NO" if "select" in self.refuse else "OK"), []

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        self.commands.append((command, *args))
        if command in self.refuse:
            return "NO", []
        if command == "search":
            return "OK", [self.unseen]
        if command == "fetch" and "HEADER.FIELDS" in args[1]:
            return "OK", [
                (
                    b"1 (UID %s RFC822.SIZE 1234 BODY[HEADER.FIELDS] {200}" % args[0].encode(),
                    HEADERS,
                ),
                b")",
            ]
        if command == "fetch":
            return "OK", [(b"1 (BODY[] {300}", self.body), b")"]
        return "OK", []

    def close(self) -> None:
        self.closed = True

    def logout(self) -> None:
        pass


def opened(server: FakeImap) -> ImapInbox:
    return ImapInbox(
        address="sender@example.com", password="app-password", connect=lambda *a, **k: server
    )


class TestImapInbox:
    def test_unread_reads_headers_only_newest_first(self) -> None:
        server = FakeImap()
        messages = opened(server).unread()
        assert [m.uid for m in messages] == ["11", "4"]
        first = messages[0]
        assert (first.sender, first.subject, first.message_id, first.size) == (
            "Sister.Reviewer@Example.com",
            "Re: Gita lesson 2",
            "<reply-1@mail>",
            1234,
        )
        # Only the topmost check, the mailbox's own, counts.
        assert first.verified is True
        fetches = [c for c in server.commands if c[0] == "fetch"]
        assert fetches and all("HEADER.FIELDS" in c[2] and "PEEK" in c[2] for c in fetches)

    def test_an_empty_inbox_is_empty_not_an_error(self) -> None:
        server = FakeImap()
        server.unseen = b""
        assert opened(server).unread() == []

    def test_the_body_is_read_without_marking_it_and_html_is_made_readable(self) -> None:
        server = FakeImap()
        inbox = opened(server)
        assert inbox.text("11") == "Her words.\n"
        assert server.commands[-1] == ("fetch", "11", "(BODY.PEEK[])")
        server.body = raw_message("<p>Her <b>words</b>.</p>", subtype="html")
        assert inbox.text("11") == "Her words."

    def test_marking_read_sets_the_seen_flag(self) -> None:
        server = FakeImap()
        opened(server).mark_read("11")
        assert server.commands[-1] == ("store", "11", "+FLAGS", "(\\Seen)")

    @pytest.mark.parametrize("refused", ["search", "fetch", "store"])
    def test_a_refusal_from_the_mailbox_is_an_error_not_silence(self, refused: str) -> None:
        server = FakeImap()
        inbox = opened(server)
        server.refuse.add(refused)
        with pytest.raises(MailboxError):
            if refused == "store":
                inbox.mark_read("11")
            elif refused == "fetch":
                inbox.text("11")
            else:
                inbox.unread()

    def test_a_failed_sign_in_says_nothing_of_the_password(self) -> None:
        server = FakeImap()
        server.refuse.add("login")
        with pytest.raises(MailboxError) as caught:
            opened(server)
        assert "app-password" not in str(caught.value) and caught.value.__cause__ is None
        assert server.closed

    def test_an_inbox_that_will_not_open_is_an_error(self) -> None:
        server = FakeImap()
        server.refuse.add("select")
        with pytest.raises(MailboxError, match="open the inbox"):
            opened(server)

    def test_address_and_password_are_both_needed(self) -> None:
        with pytest.raises(ValueError):
            ImapInbox(address="", password="x", connect=FakeImap)
