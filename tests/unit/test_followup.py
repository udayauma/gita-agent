"""Following up with reviewers: the role, the banner, the weekly summary and the
reminder. Every name, address and reply here is invented."""

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from gita.deliver.feedback import FEEDBACK_PREFIX, Incoming, collect_feedback
from gita.deliver.followup import (
    REMINDER_SUBJECT,
    SUMMARY_SUBJECT,
    FollowupError,
    Reminded,
    ReminderUnconfirmed,
    Reply,
    build_summary,
    find_reviewer,
    read_reminders,
    read_replies,
    reminder_key,
    reminder_refusal,
    send_reminder,
    send_weekly_summary,
    summary_key,
)
from gita.deliver.mail import MailError
from gita.deliver.recipients import (
    RECIPIENTS_KEY,
    Recipient,
    add_recipient,
    person_id,
    read_recipients,
)
from gita.deliver.reviewers import send_to_reviewers, with_note
from gita.deliver.run import Rendered
from gita.deliver.store import LocalObjectStore

PACK = Path(__file__).resolve().parents[2] / "packs" / "chaganti-gita-telugu"
SUNDAY = date(2027, 1, 3)
ADDED = date(2026, 12, 1)
AKKA = "akka.reviewer@example.com"
RAVI = "ravi.reviewer@example.com"
UNNAMED = "third.reviewer@example.com"
OWNER = "learner@example.com"
BANNER = (PACK / "reviewer_banner.txt").read_text(encoding="utf-8")
REMINDER = (PACK / "reviewer_reminder.txt").read_text(encoding="utf-8")


class Box:
    """A mailer for one address that writes into a shared list."""

    def __init__(self, sent: list[dict[str, Any]], to: str, fail: bool = False) -> None:
        self.sent, self.to, self.fail = sent, to, fail

    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        if self.fail:
            raise MailError("mail was not sent (SMTPException)")
        self.sent.append({"to": self.to, "subject": subject, "text": text, "html": html})
        return f"<{len(self.sent)}@test>"


def three_reviewers(store: LocalObjectStore) -> list[Recipient]:
    add_recipient(store, AKKA, "Akka", ADDED)
    add_recipient(store, RAVI, "Ravi", ADDED)
    add_recipient(store, UNNAMED, "", ADDED)
    return read_recipients(store)


def file_reply(
    store: LocalObjectStore, address: str | None, day: date, lesson: int | None, name: str = "x"
) -> None:
    """A stored reply as the daily job writes it; ``address`` None is an older record."""
    record: dict[str, Any] = {
        "received_on": day.isoformat(),
        "from": name,
        "lesson_no": lesson,
        "text": "Invented words.",
        "forwarded": True,
    }
    if address is not None:
        record["person"] = person_id(address)
    count = len(store.list(FEEDBACK_PREFIX))
    store.write(f"{FEEDBACK_PREFIX}{count:04d}.json", json.dumps(record).encode("utf-8"))


def note_reminder(store: LocalObjectStore, address: str, day: date, state: str = "sent") -> None:
    """A reminder record as ``send_reminder`` leaves it."""
    store.write(reminder_key(person_id(address), day), json.dumps({"state": state}).encode())


class TestRole:
    def test_a_list_stored_before_roles_existed_still_loads(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        old = [{"email": AKKA, "name": "Akka", "added_on": "2026-12-01"}]
        store.write(RECIPIENTS_KEY, json.dumps(old).encode("utf-8"))
        [reviewer] = read_recipients(store)
        assert reviewer.role == "reviewer"

    def test_a_new_reviewer_is_stored_with_the_role(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        add_recipient(store, AKKA, "Akka", ADDED)
        [stored] = json.loads(store.read(RECIPIENTS_KEY) or b"")
        # Nothing about reminders is kept on the person: it is read from the records.
        assert stored == {
            "email": AKKA,
            "name": "Akka",
            "added_on": "2026-12-01",
            "role": "reviewer",
        }
        assert read_recipients(store)[0].role == "reviewer"

    def test_no_other_role_is_accepted(self) -> None:
        with pytest.raises(ValueError):
            Recipient.model_validate({"email": AKKA, "added_on": "2026-12-01", "role": "owner"})


LESSON = Rendered(
    subject="Gita lesson 2",
    text="Where we are\n\nThe lesson.\n",
    html='<div style="max-width:36em"><h2>Where we are</h2><p>The lesson.</p></div>',
)
NOTE = "You are a reviewer.\n\n1. Is it faithful?"


class TestBanner:
    def test_the_pack_holds_the_line_the_owner_approved(self) -> None:
        assert BANNER.strip() == (
            "Sent to you as a reviewer, at Udaya's invitation. "
            "A reply to any lesson that catches your attention is plenty."
        )

    def test_the_banner_is_the_first_thing_a_reviewer_reads_in_both_versions(self) -> None:
        reviewed = with_note(LESSON, NOTE, BANNER)
        line = BANNER.strip()
        assert reviewed.subject == LESSON.subject
        assert reviewed.text.startswith(line + "\n" + "-" * 40 + "\n\nWhere we are")
        assert reviewed.text.rstrip().endswith("1. Is it faithful?")
        assert reviewed.html is not None
        escaped = line.replace("'", "&#x27;")
        assert reviewed.html.startswith('<div style="max-width:36em"><p style=')
        assert 0 < reviewed.html.index(escaped) < reviewed.html.index("Where we are")
        assert reviewed.html.count(escaped) == 1
        # The note is still at the foot.
        assert reviewed.html.index("You are a reviewer.") > reviewed.html.index("The lesson.")

    def test_a_page_with_no_outer_block_gets_the_banner_in_front(self) -> None:
        bare = Rendered(subject="s", text="t", html="<p>The lesson.</p>")
        page = with_note(bare, NOTE, "A <line>.").html
        assert page is not None and page.startswith("<p style=")
        assert "A &lt;line&gt;.</p><p>The lesson.</p>" in page

    def test_without_a_banner_the_message_is_as_it_was(self) -> None:
        plain = with_note(LESSON, NOTE)
        assert plain.text.startswith("Where we are")
        assert plain.html is not None and plain.html.startswith('<div style="max-width:36em"><h2>')
        assert with_note(Rendered(subject="s", text="t"), NOTE, BANNER).html is None

    def test_reviewers_get_the_banner_and_the_welcome_is_unchanged(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        add_recipient(store, AKKA, "Akka", ADDED)
        sent: list[dict[str, Any]] = []
        welcome = Rendered(subject="Welcome", text="Hello.\n", html="<div><p>Hello.</p></div>")
        problems = send_to_reviewers(
            store=store,
            reviewers=read_recipients(store),
            mailer_for=lambda address: Box(sent, address),
            lesson=LESSON,
            welcome=welcome,
            note=NOTE,
            today=SUNDAY,
            banner=BANNER,
        )
        assert problems == []
        first, lesson = sent
        assert (first["text"], first["html"]) == (welcome.text, welcome.html)
        assert lesson["text"].startswith("Sent to you as a reviewer")
        # The learner's own copy is the lesson as rendered, which has no such line.
        assert "Sent to you as a reviewer" not in LESSON.text + (LESSON.html or "")


class Inbox:
    def __init__(self, *messages: Incoming) -> None:
        self.messages = list(messages)
        self.read: list[str] = []

    def unread(self) -> list[Incoming]:
        return [m for m in self.messages if m.uid not in self.read]

    def text(self, uid: str) -> str:
        return "Invented words."

    def mark_read(self, uid: str) -> None:
        self.read.append(uid)

    def close(self) -> None:
        pass


def reply_from(uid: str, sender: str, subject: str = "Re: Gita lesson 4") -> Incoming:
    return Incoming(
        uid=uid, sender=sender, subject=subject, message_id=f"<{uid}@mail>", verified=True
    )


def collect(store: LocalObjectStore, inbox: Inbox, day: date, fail_forward: bool = False) -> Any:
    people = {r.email: r.shown_as for r in read_recipients(store)}
    people[OWNER] = "the learner"
    return collect_feedback(
        inbox=inbox,
        store=store,
        people=people,
        owner=OWNER,
        forward=Box([], OWNER, fail=fail_forward),
        today=day,
    )


class TestWhoAReplyIsFrom:
    def test_a_record_names_the_person_by_id_and_never_by_address(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        collect(store, Inbox(reply_from("1", "Akka.Reviewer@Example.com")), SUNDAY)
        [key] = store.list(FEEDBACK_PREFIX)
        raw = (store.read(key) or b"").decode("utf-8")
        record = json.loads(raw)
        assert record["person"] == person_id(AKKA) and record["from"] == "Akka"
        assert "@" not in raw and "example.com" not in raw.lower()
        assert read_replies(store, strict=True) == [
            Reply(person=person_id(AKKA), name="Akka", received_on=SUNDAY, lesson_no=4)
        ]

    def test_older_records_and_damaged_ones_do_not_stop_the_summary(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        file_reply(store, None, SUNDAY, 3, name="Akka (sender not verified)")
        store.write(f"{FEEDBACK_PREFIX}zz-broken.json", b"not json")
        store.write(f"{FEEDBACK_PREFIX}zz-no-date.json", b'{"person": "abc"}')
        assert read_replies(store) == [
            Reply(person="", name="Akka", received_on=SUNDAY, lesson_no=3)
        ]

    def test_for_a_reminder_a_reply_that_cannot_be_read_is_an_error(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        file_reply(store, AKKA, SUNDAY, 3)
        store.write(f"{FEEDBACK_PREFIX}zz-broken.json", b"not json")
        with pytest.raises(FollowupError, match="1 stored reply could not be read"):
            read_replies(store, strict=True)

        class Unreadable(LocalObjectStore):
            def read(self, key: str) -> bytes | None:
                raise OSError("the bucket did not answer")

        clean = LocalObjectStore(tmp_path / "clean")
        file_reply(clean, AKKA, SUNDAY, 3)
        file_reply(clean, AKKA, SUNDAY, 4)
        with pytest.raises(FollowupError, match="2 stored replies could not be read"):
            read_replies(Unreadable(tmp_path / "clean"), strict=True)
        assert read_replies(Unreadable(tmp_path / "clean")) == []

    def test_reminder_records_are_read_by_person_and_doubt_counts_as_unconfirmed(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        note_reminder(store, AKKA, date(2026, 12, 1))
        note_reminder(store, AKKA, date(2026, 12, 20), state="sending")
        store.write(reminder_key(person_id(RAVI), SUNDAY), b"not json")
        assert read_reminders(store, strict=True) == {
            person_id(AKKA): [
                Reminded(on=date(2026, 12, 1), confirmed=True),
                Reminded(on=date(2026, 12, 20), confirmed=False),
            ],
            person_id(RAVI): [Reminded(on=SUNDAY, confirmed=False)],
        }
        store.write("reminders/stray.json", b"{}")
        assert len(read_reminders(store)) == 2
        with pytest.raises(FollowupError, match="earlier reminder could not be read"):
            read_reminders(store, strict=True)

    def test_filing_a_reply_leaves_the_list_of_reviewers_alone(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        before = store.read(RECIPIENTS_KEY)
        collect(store, Inbox(reply_from("1", AKKA), reply_from("2", OWNER)), SUNDAY)
        assert store.read(RECIPIENTS_KEY) == before


def went(*days_ago: int, confirmed: bool = True) -> list[Reminded]:
    return [Reminded(on=SUNDAY - timedelta(days=n), confirmed=confirmed) for n in days_ago]


class TestTheReminderRule:
    def test_someone_who_has_never_replied_or_been_reminded_may_be_reminded(self) -> None:
        assert reminder_refusal(None, [], SUNDAY) is None

    def test_not_within_fourteen_days_of_their_last_reply(self) -> None:
        replied = SUNDAY - timedelta(days=13)
        refusal = reminder_refusal(replied, [], SUNDAY)
        assert refusal is not None and "they replied on 2026-12-21" in refusal
        assert "one can go from 2027-01-04" in refusal
        assert reminder_refusal(SUNDAY - timedelta(days=14), [], SUNDAY) is None

    def test_not_within_fourteen_days_of_the_last_reminder(self) -> None:
        refusal = reminder_refusal(None, went(13), SUNDAY)
        assert refusal is not None and "a reminder went on 2026-12-21" in refusal
        assert "another can go from 2027-01-04" in refusal
        assert reminder_refusal(None, went(14), SUNDAY) is None

    def test_a_reminder_never_confirmed_blocks_and_says_it_may_have_gone(self) -> None:
        refusal = reminder_refusal(None, went(13, confirmed=False), SUNDAY)
        assert refusal == (
            "a reminder was begun on 2026-12-21 and never confirmed, so it may or may not "
            "have gone; check before trying again, and none is sent before 2027-01-04"
        )
        # After the fourteen days it counts as one reminder, like any other.
        assert reminder_refusal(None, went(14, confirmed=False), SUNDAY) is None
        assert reminder_refusal(None, went(40, 14, confirmed=False), SUNDAY) is not None

    def test_no_third_reminder_until_they_reply(self) -> None:
        refusal = reminder_refusal(None, went(80, 60), SUNDAY)
        assert refusal == "2 reminders have gone without a reply; no more are sent until they reply"
        # A reply older than both does not lift it; one since the last reminder does.
        assert reminder_refusal(SUNDAY - timedelta(days=90), went(80, 60), SUNDAY)
        assert reminder_refusal(SUNDAY - timedelta(days=30), went(80, 60), SUNDAY) is None

    def test_the_count_is_of_reminders_since_the_last_reply_only(self) -> None:
        # Two reminders, a reply, then one more: a fourth is allowed, a fifth is not.
        replied = SUNDAY - timedelta(days=50)
        assert reminder_refusal(replied, went(80, 60, 20), SUNDAY) is None
        refusal = reminder_refusal(replied, went(80, 60, 35, 20), SUNDAY)
        assert refusal is not None and "2 reminders have gone" in refusal


class TestWeeklySummary:
    def filled(self, tmp_path: Path) -> tuple[LocalObjectStore, list[Recipient]]:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        file_reply(store, AKKA, SUNDAY, 5)
        file_reply(store, AKKA, SUNDAY - timedelta(days=6), 3)
        file_reply(store, AKKA, SUNDAY - timedelta(days=2), 3)
        file_reply(store, AKKA, SUNDAY - timedelta(days=7), 1)  # last week's
        file_reply(store, RAVI, date(2026, 12, 10), 2)
        note_reminder(store, UNNAMED, date(2026, 12, 28))
        return store, read_recipients(store)

    def test_what_the_summary_says(self, tmp_path: Path) -> None:
        store, reviewers = self.filled(tmp_path)
        assert build_summary(reviewers, read_replies(store), read_reminders(store), SUNDAY) == (
            "Replies from your reviewers, 2026-12-28 to 2027-01-03.\n"
            "\n"
            "Akka (reviewer)\n"
            "  3 replies this week, on lessons 3 and 5.\n"
            "\n"
            "Ravi (reviewer)\n"
            "  No reply this week. Their last reply was on 2026-12-10.\n"
            "  A reminder can be sent now.\n"
            "\n"
            "t***@example.com (reviewer)\n"
            "  No reply yet.\n"
            "  A reminder cannot be sent now: a reminder went on 2026-12-28, less than "
            "14 days ago; another can go from 2027-01-11.\n"
            "\n"
            "A reminder goes out only if you ask for one.\n"
        )

    def test_replies_without_a_lesson_number_or_a_sender_are_said_plainly(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        reviewers = three_reviewers(store)
        file_reply(store, AKKA, SUNDAY, None)
        file_reply(store, RAVI, SUNDAY, 7)
        file_reply(store, RAVI, SUNDAY, None)
        file_reply(store, None, SUNDAY, 2, name="the learner")
        file_reply(store, None, SUNDAY - timedelta(days=30), 2, name="the learner")
        text = build_summary(reviewers, read_replies(store), read_reminders(store), SUNDAY)
        assert "  1 reply this week, not tied to a lesson number.\n" in text
        assert "  2 replies this week, on lesson 7, and 1 not tied to a lesson number.\n" in text
        assert (
            "1 reply filed this week does not record who sent it, and is not counted above.\n"
            in text
        )
        assert "example.com" not in text.replace("t***@example.com", "")

    def test_an_older_reply_is_placed_by_the_name_it_was_filed_under(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        reviewers = three_reviewers(store)
        file_reply(store, None, SUNDAY - timedelta(days=3), 2, name="Akka")
        file_reply(store, None, SUNDAY - timedelta(days=9), 1, name="t***@example.com")
        text = build_summary(reviewers, read_replies(store), {}, SUNDAY)
        assert "Akka (reviewer)\n  1 reply this week, on lesson 2.\n" in text
        assert (
            "t***@example.com (reviewer)\n"
            "  No reply this week. Their last reply was on 2026-12-25.\n"
            "  A reminder cannot be sent now: they replied on 2026-12-25" in text
        )
        assert "not counted above" not in text

    def test_it_goes_to_the_owner_on_a_sunday_and_only_once(self, tmp_path: Path) -> None:
        store, reviewers = self.filled(tmp_path)
        sent: list[dict[str, Any]] = []
        outcomes = [
            send_weekly_summary(
                store=store, mailer=Box(sent, OWNER), reviewers=reviewers, today=SUNDAY
            )
            for _ in range(2)
        ]
        assert outcomes == ["sent", "already_sent"]
        [message] = sent
        assert (message["to"], message["subject"]) == (OWNER, SUMMARY_SUBJECT)
        assert SUMMARY_SUBJECT == "Gita Sadhana: this week's feedback"
        assert "Akka (reviewer)" in message["text"]
        assert json.loads(store.read(summary_key(SUNDAY)) or b"")["state"] == "sent"
        assert summary_key(SUNDAY) == "summaries/2027-01-03.json"

    @pytest.mark.parametrize("days_on", [1, 2, 3, 4, 5, 6])
    def test_nothing_on_a_weekday(self, tmp_path: Path, days_on: int) -> None:
        store, reviewers = self.filled(tmp_path)
        sent: list[dict[str, Any]] = []
        day = SUNDAY + timedelta(days=days_on)
        outcome = send_weekly_summary(
            store=store, mailer=Box(sent, OWNER), reviewers=reviewers, today=day
        )
        assert outcome == "not_sunday" and sent == [] and store.list("summaries/") == []

    def test_nothing_when_there_are_no_reviewers(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        sent: list[dict[str, Any]] = []
        outcome = send_weekly_summary(
            store=store, mailer=Box(sent, OWNER), reviewers=[], today=SUNDAY
        )
        assert outcome == "no_reviewers" and sent == [] and store.list("summaries/") == []

    def test_a_dry_run_sends_and_records_nothing(self, tmp_path: Path) -> None:
        store, reviewers = self.filled(tmp_path)
        sent: list[dict[str, Any]] = []
        outcome = send_weekly_summary(
            store=store, mailer=Box(sent, OWNER), reviewers=reviewers, today=SUNDAY, dry_run=True
        )
        assert outcome == "dry_run" and sent == [] and store.list("summaries/") == []

    def test_a_send_that_fails_is_not_tried_again_that_day(self, tmp_path: Path) -> None:
        store, reviewers = self.filled(tmp_path)
        sent: list[dict[str, Any]] = []
        with pytest.raises(MailError):
            send_weekly_summary(
                store=store, mailer=Box(sent, OWNER, fail=True), reviewers=reviewers, today=SUNDAY
            )
        # The claim was made before the send, so a second run cannot send a second copy.
        again = send_weekly_summary(
            store=store, mailer=Box(sent, OWNER), reviewers=reviewers, today=SUNDAY
        )
        assert again == "unconfirmed" and sent == []

    def test_a_run_that_loses_the_race_for_the_claim_sends_nothing(self, tmp_path: Path) -> None:
        class Raced(LocalObjectStore):
            def read(self, key: str) -> bytes | None:
                # The other run's claim appears between this run's look and its claim.
                if key.startswith("summaries/") and not getattr(self, "looked", False):
                    self.looked = True
                    super().write(key, b'{"state": "sent"}')
                    return None
                return super().read(key)

        store, reviewers = self.filled(tmp_path)
        sent: list[dict[str, Any]] = []
        outcome = send_weekly_summary(
            store=Raced(tmp_path), mailer=Box(sent, OWNER), reviewers=reviewers, today=SUNDAY
        )
        assert outcome == "already_sent" and sent == []


class TestReminder:
    def remind(
        self,
        store: LocalObjectStore,
        sent: list[dict[str, Any]],
        who: str = "akka",
        day: date = SUNDAY,
        **more: Any,
    ) -> Any:
        fail = more.pop("fail", False)
        return send_reminder(
            store=store,
            reviewers=read_recipients(store),
            who=who,
            text=REMINDER,
            mailer_for=lambda address: Box(sent, address, fail=fail),
            today=day,
            **more,
        )

    def test_the_text_is_kind_and_says_nothing_of_silence(self) -> None:
        text = REMINDER.lower()
        assert "no obligation" in text and "is enough" in text and "is plenty" in text
        for unwelcome in ("@", "remind", "haven't", "have not", "missed", "since", "weeks", "days"):
            assert unwelcome not in text
        assert 4 <= sum(REMINDER.count(mark) for mark in ".?!") <= 6

    def test_who_is_found_by_name_in_any_capitals_or_by_address(self, tmp_path: Path) -> None:
        reviewers = three_reviewers(LocalObjectStore(tmp_path))
        assert find_reviewer(reviewers, " AKKA ").email == AKKA
        assert find_reviewer(reviewers, "Third.Reviewer@Example.com").email == UNNAMED

    @pytest.mark.parametrize("who", ["Nobody", "nobody@example.com", "", "not@an address"])
    def test_someone_who_is_not_registered_is_refused(self, tmp_path: Path, who: str) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        sent: list[dict[str, Any]] = []
        with pytest.raises(FollowupError):
            self.remind(store, sent, who=who)
        assert sent == []

    def test_a_name_two_people_share_is_refused(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        add_recipient(store, "other.akka@example.com", "akka", ADDED)
        sent: list[dict[str, Any]] = []
        with pytest.raises(FollowupError, match="2 reviewers have that name"):
            self.remind(store, sent)
        assert sent == []
        assert self.remind(store, sent, who=AKKA).sent is True

    def test_an_allowed_reminder_is_one_plain_email_and_is_recorded(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        listed = store.read(RECIPIENTS_KEY)
        sent: list[dict[str, Any]] = []
        result = self.remind(store, sent)
        assert (result.name, result.allowed, result.sent, result.reason) == ("Akka", True, True, "")
        [message] = sent
        assert message["to"] == AKKA and message["html"] is None
        assert message["subject"] == REMINDER_SUBJECT == "A gentle note from Gita Sadhana"
        assert message["text"] == REMINDER.strip() + "\n"
        [key] = store.list("reminders/")
        assert key == f"reminders/{person_id(AKKA)}/2027-01-03.json"
        record = (store.read(key) or b"").decode("utf-8")
        assert json.loads(record)["state"] == "sent" and "example.com" not in record
        assert store.read(RECIPIENTS_KEY) == listed

    def test_the_claim_is_in_the_store_before_the_email_goes(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        seen: list[Any] = []

        class Watching:
            def send(self, *, subject: str, text: str, html: str | None = None) -> str:
                seen.append(json.loads(store.read(reminder_key(person_id(AKKA), SUNDAY)) or b""))
                return "<1@test>"

        send_reminder(
            store=store,
            reviewers=read_recipients(store),
            who="akka",
            text=REMINDER,
            mailer_for=lambda address: Watching(),
            today=SUNDAY,
        )
        assert seen == [{"state": "sending", "claimed_on": "2027-01-03"}]

    def test_two_runs_at_once_send_one_reminder(self, tmp_path: Path) -> None:
        class Raced(LocalObjectStore):
            """The other run's claim lands after this run has read the records."""

            def create(self, key: str, data: bytes) -> None:
                super().write(key, b'{"state": "sending"}')
                super().create(key, data)

        three_reviewers(LocalObjectStore(tmp_path))
        sent: list[dict[str, Any]] = []
        result = self.remind(Raced(tmp_path), sent)
        assert (result.allowed, result.sent) == (False, False)
        assert "another run has begun a reminder to them today" in result.reason
        assert sent == []

    def test_refused_within_fourteen_days_of_a_reminder(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        sent: list[dict[str, Any]] = []
        self.remind(store, sent)
        result = self.remind(store, sent, day=SUNDAY + timedelta(days=13))
        assert (result.allowed, result.sent) == (False, False)
        assert "a reminder went on 2027-01-03" in result.reason
        assert len(sent) == 1 and len(store.list("reminders/")) == 1
        # Ravi has had none.
        assert self.remind(store, sent, who="ravi", day=SUNDAY + timedelta(days=1)).sent is True

    def test_refused_within_fourteen_days_of_a_reply(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        file_reply(store, AKKA, SUNDAY - timedelta(days=3), 2)
        sent: list[dict[str, Any]] = []
        result = self.remind(store, sent)
        assert result.sent is False and "they replied on 2026-12-31" in result.reason
        assert sent == [] and store.list("reminders/") == []
        # Someone else's reply does not count against Ravi.
        assert self.remind(store, sent, who="ravi").sent is True

    def test_a_reply_filed_before_replies_named_a_person_still_holds_it_back(
        self, tmp_path: Path
    ) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        file_reply(store, None, SUNDAY - timedelta(days=3), 2, name="Akka (sender not verified)")
        sent: list[dict[str, Any]] = []
        assert "they replied on 2026-12-31" in self.remind(store, sent).reason
        assert sent == []

    def test_refused_when_a_stored_reply_cannot_be_read(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        store.write(f"{FEEDBACK_PREFIX}broken.json", b"not json")
        sent: list[dict[str, Any]] = []
        for dry_run in (False, True):
            with pytest.raises(FollowupError, match="could not be read, so it is not known"):
                self.remind(store, sent, dry_run=dry_run)
        assert sent == [] and store.list("reminders/") == []

    def test_refused_when_an_earlier_reminder_cannot_be_read(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        store.write("reminders/stray.json", b"{}")
        sent: list[dict[str, Any]] = []
        with pytest.raises(FollowupError, match="earlier reminder could not be read"):
            self.remind(store, sent)
        assert sent == []

    def test_two_reminders_then_no_more_until_a_reply(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        sent: list[dict[str, Any]] = []
        assert self.remind(store, sent).sent is True
        assert self.remind(store, sent, day=SUNDAY + timedelta(days=14)).sent is True
        third = self.remind(store, sent, day=SUNDAY + timedelta(days=60))
        assert third.sent is False and "no more are sent until they reply" in third.reason
        assert len(sent) == 2
        # She replies; the daily job files it; a fortnight later one may go again.
        replied = SUNDAY + timedelta(days=61)
        collect(store, Inbox(reply_from("1", AKKA)), replied)
        assert self.remind(store, sent, day=replied + timedelta(days=13)).sent is False
        assert self.remind(store, sent, day=replied + timedelta(days=14)).sent is True
        # One reminder since her reply, not three: a second is still allowed, a third not.
        assert self.remind(store, sent, day=replied + timedelta(days=28)).sent is True
        last = self.remind(store, sent, day=replied + timedelta(days=42))
        assert last.sent is False and "2 reminders have gone" in last.reason
        assert len(sent) == 4

    def test_a_send_that_fails_blocks_a_second_try_and_says_why(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        sent: list[dict[str, Any]] = []
        with pytest.raises(ReminderUnconfirmed) as caught:
            self.remind(store, sent, fail=True)
        message = str(caught.value)
        assert "the reminder to Akka failed while being sent (MailError)" in message
        assert "may or may not have gone; check before trying again" in message
        assert "example.com" not in message
        for days_on in (0, 13):
            again = self.remind(store, sent, day=SUNDAY + timedelta(days=days_on))
            assert again.sent is False
            assert "begun on 2027-01-03 and never confirmed" in again.reason
            assert "may or may not have gone; check before trying again" in again.reason
        assert sent == []
        assert self.remind(store, sent, day=SUNDAY + timedelta(days=14)).sent is True

    def test_a_reminder_sent_but_not_marked_as_sent_is_not_sent_again(self, tmp_path: Path) -> None:
        class ClaimsOnly(LocalObjectStore):
            def write(self, key: str, data: bytes) -> None:
                raise OSError("read-only")

        three_reviewers(LocalObjectStore(tmp_path))
        sent: list[dict[str, Any]] = []
        assert self.remind(ClaimsOnly(tmp_path), sent).sent is True
        again = self.remind(LocalObjectStore(tmp_path), sent)
        assert again.sent is False and "may or may not have gone" in again.reason
        assert len(sent) == 1

    def test_a_dry_run_says_what_would_happen_and_does_nothing(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        sent: list[dict[str, Any]] = []
        result = self.remind(store, sent, dry_run=True)
        assert (result.allowed, result.sent, result.text) == (True, False, REMINDER.strip() + "\n")
        assert store.list("reminders/") == []
        file_reply(store, AKKA, SUNDAY, 2)
        refused = self.remind(store, sent, dry_run=True)
        assert refused.allowed is False and "they replied on" in refused.reason
        assert sent == [] and store.list("reminders/") == []

    def test_an_empty_text_is_never_sent(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        three_reviewers(store)
        sent: list[dict[str, Any]] = []
        with pytest.raises(FollowupError, match="empty"):
            send_reminder(
                store=store,
                reviewers=read_recipients(store),
                who="akka",
                text=" \n",
                mailer_for=lambda address: Box(sent, address),
                today=SUNDAY,
            )
        assert sent == []
