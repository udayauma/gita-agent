"""Delivery: storage, mail, and the once-a-day run. All text is invented."""

import smtplib
import time
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from gita.deliver import mail as mail_module
from gita.deliver.mail import MailError, SmtpMailer, build_message
from gita.deliver.run import MAX_SKIPS, DeliveryError, Rendered, deliver_once
from gita.deliver.store import (
    AlreadyExists,
    GcsObjectStore,
    LessonStore,
    LocalObjectStore,
    lesson_key,
)
from gita.deliver.welcome import WELCOME_KEY, WelcomeError, render_welcome, send_welcome
from gita.models import LearnerState, LessonRecord
from tests.support.lessons import GOOD_STRETCH, ScriptedGenerator, compose_talk, paraphrase

DAY = date(2026, 12, 29)
NEXT_DAY = date(2026, 12, 30)


def lesson(number: int, day: date = DAY) -> LessonRecord:
    record = compose_talk(
        ScriptedGenerator(
            paraphrase(GOOD_STRETCH),
            {
                "what_it_means": "",
                "thought": "He says an invented thing about work.",
                "question": "What do you notice?",
            },
        )
    )
    assert record is not None
    return record.model_copy(update={"lesson_no": number, "lesson_date": day})


class FakeMailer:
    def __init__(self, fail_on: tuple[int, ...] = ()) -> None:
        self.sent: list[dict[str, Any]] = []
        self.fail_on = fail_on

    def send(self, *, subject: str, text: str, html: str | None = None) -> str:
        if len(self.sent) + 1 in self.fail_on:
            self.sent.append({"subject": subject, "text": text, "failed": True})
            raise MailError("mail was not sent (SMTPException)")
        self.sent.append({"subject": subject, "text": text, "html": html})
        return f"<message-{len(self.sent)}@test>"


def render(record: LessonRecord) -> Rendered:
    return Rendered(subject=f"Lesson {record.lesson_no}", text="(text)", html="<p>(html)</p>")


class Composer:
    """Composes invented lessons; lesson numbers in ``empty`` hold no teaching."""

    def __init__(self, empty: tuple[int, ...] = (), error: Exception | None = None) -> None:
        self.empty = empty
        self.error = error
        self.asked: list[int] = []

    def __call__(self, number: int, day: date) -> LessonRecord | None:
        self.asked.append(number)
        if self.error is not None:
            raise self.error
        return None if number in self.empty else lesson(number, day)


def run(store: LessonStore, mailer: FakeMailer, composer: Composer, **kwargs: Any) -> Any:
    return deliver_once(
        today=kwargs.pop("today", DAY),
        store=store,
        total_lessons=kwargs.pop("total_lessons", 181),
        compose=composer,
        render=render,
        mailer=mailer,
        **kwargs,
    )


@pytest.fixture
def store(tmp_path: Path) -> LessonStore:
    return LessonStore(LocalObjectStore(tmp_path))


class TestLocalObjectStore:
    def test_read_write_and_list(self, tmp_path: Path) -> None:
        objects = LocalObjectStore(tmp_path)
        assert objects.read("a/b.json") is None
        assert objects.list("a/") == []
        objects.write("a/b.json", b"1")
        objects.write("a/b.json", b"2")
        objects.write("a/c.json", b"3")
        assert objects.read("a/b.json") == b"2"
        assert objects.list("a/") == ["a/b.json", "a/c.json"]

    def test_a_prefix_is_matched_as_text_like_a_bucket(self, tmp_path: Path) -> None:
        objects = LocalObjectStore(tmp_path)
        objects.write("canon/canon.json", b"1")
        objects.write("canon/canon.json.bak", b"2")
        objects.write("segments/a.jsonl", b"3")
        assert objects.list("canon/canon.json") == ["canon/canon.json", "canon/canon.json.bak"]
        assert objects.list("seg") == ["segments/a.jsonl"]
        assert objects.list("") == ["canon/canon.json", "canon/canon.json.bak", "segments/a.jsonl"]

    def test_create_refuses_to_replace(self, tmp_path: Path) -> None:
        objects = LocalObjectStore(tmp_path)
        objects.create("x.json", b"first")
        with pytest.raises(AlreadyExists):
            objects.create("x.json", b"second")
        assert objects.read("x.json") == b"first"


class PreconditionFailed(Exception):
    pass


class FakeBlob:
    def __init__(self, bucket: "FakeBucket", name: str) -> None:
        self.bucket, self.name = bucket, name

    def exists(self, timeout: float) -> bool:
        return self.name in self.bucket.objects

    def download_as_bytes(self, timeout: float) -> bytes:
        return self.bucket.objects[self.name]

    def upload_from_string(self, data: bytes, **kwargs: Any) -> None:
        self.bucket.uploads.append(kwargs)
        if kwargs.get("if_generation_match") == 0 and self.name in self.bucket.objects:
            raise PreconditionFailed("exists")
        self.bucket.objects[self.name] = data


class FakeBucket:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.uploads: list[dict[str, Any]] = []

    def blob(self, name: str) -> FakeBlob:
        return FakeBlob(self, name)


class FakeStorageClient:
    def __init__(self) -> None:
        self.buckets: dict[str, FakeBucket] = {}

    def bucket(self, name: str) -> FakeBucket:
        return self.buckets.setdefault(name, FakeBucket())

    def list_blobs(self, bucket: str, prefix: str, timeout: float) -> list[FakeBlob]:
        held = self.buckets[bucket]
        return [FakeBlob(held, name) for name in held.objects if name.startswith(prefix)]


class TestGcsObjectStore:
    def make(self) -> tuple[GcsObjectStore, FakeBucket]:
        client = FakeStorageClient()
        store = GcsObjectStore(client, "private-bucket", PreconditionFailed)
        return store, client.buckets["private-bucket"]

    def test_read_write_and_list(self) -> None:
        objects, bucket = self.make()
        assert objects.read("state.json") is None
        objects.write("state.json", b"{}")
        objects.write("lessons/2026-12-29.json", b"{}")
        assert objects.read("state.json") == b"{}"
        assert objects.list("lessons/") == ["lessons/2026-12-29.json"]
        assert all(upload["timeout"] > 0 for upload in bucket.uploads)

    def test_create_asks_the_bucket_to_refuse_a_replacement(self) -> None:
        objects, bucket = self.make()
        objects.create("lessons/2026-12-29.json", b"first")
        assert bucket.uploads[-1]["if_generation_match"] == 0
        with pytest.raises(AlreadyExists):
            objects.create("lessons/2026-12-29.json", b"second")
        assert objects.read("lessons/2026-12-29.json") == b"first"


class TestLessonStore:
    def test_a_new_learner_starts_at_lesson_one(self, store: LessonStore) -> None:
        assert store.read_state() == LearnerState()
        assert store.newest_lesson() is None
        assert store.lesson_for(DAY) is None

    def test_state_round_trips(self, store: LessonStore) -> None:
        state = LearnerState(next_lesson_no=12, last_sent_date=DAY)
        store.write_state(state)
        assert store.read_state() == state

    def test_a_lesson_record_is_written_once(self, store: LessonStore) -> None:
        store.record_lesson(lesson(1))
        with pytest.raises(AlreadyExists):
            store.record_lesson(lesson(2))
        saved = store.lesson_for(DAY)
        assert saved is not None and saved.lesson_no == 1
        assert lesson_key(DAY) == "lessons/2026-12-29.json"

    def test_newest_lesson_is_the_latest_by_date(self, store: LessonStore) -> None:
        store.record_lesson(lesson(1, DAY))
        store.record_lesson(lesson(2, NEXT_DAY))
        newest = store.newest_lesson()
        assert newest is not None and newest.lesson_no == 2

    def test_state_behind_the_records_is_repaired(self, store: LessonStore) -> None:
        store.record_lesson(lesson(4))
        store.write_state(LearnerState(next_lesson_no=4))
        assert store.reconciled_state() == LearnerState(next_lesson_no=5, last_sent_date=DAY)
        assert store.read_state().next_lesson_no == 5

    def test_reconciling_without_saving_leaves_the_file_alone(self, store: LessonStore) -> None:
        store.record_lesson(lesson(4))
        store.write_state(LearnerState(next_lesson_no=4))
        assert store.reconciled_state(save=False).next_lesson_no == 5
        assert store.read_state().next_lesson_no == 4

    def test_state_ahead_of_the_records_is_left_alone(self, store: LessonStore) -> None:
        # Skipped stretches leave no record, so the state may rightly be further on.
        store.record_lesson(lesson(4))
        store.write_state(LearnerState(next_lesson_no=7, last_sent_date=DAY))
        assert store.reconciled_state().next_lesson_no == 7


class TestDeliverOnce:
    def test_sends_the_next_lesson_records_it_and_advances(self, store: LessonStore) -> None:
        mailer, composer = FakeMailer(), Composer()
        result = run(store, mailer, composer)
        assert (result.outcome, result.lesson_no, result.message_id) == (
            "sent",
            1,
            "<message-1@test>",
        )
        assert [m["subject"] for m in mailer.sent] == ["Lesson 1"]
        assert mailer.sent[0]["html"] == "<p>(html)</p>"
        saved = store.lesson_for(DAY)
        assert saved is not None and saved.lesson_no == 1
        assert store.read_state() == LearnerState(next_lesson_no=2, last_sent_date=DAY)

    def test_a_second_run_on_the_same_day_sends_nothing(self, store: LessonStore) -> None:
        run(store, FakeMailer(), Composer())
        mailer, composer = FakeMailer(), Composer()
        result = run(store, mailer, composer)
        assert result.outcome == "already_sent"
        assert (mailer.sent, composer.asked) == ([], [])

    def test_the_next_day_sends_the_next_lesson(self, store: LessonStore) -> None:
        run(store, FakeMailer(), Composer())
        result = run(store, FakeMailer(), Composer(), today=NEXT_DAY)
        assert (result.outcome, result.lesson_no) == ("sent", 2)

    def test_stretches_with_no_teaching_are_stepped_past(self, store: LessonStore) -> None:
        composer = Composer(empty=(1, 2))
        result = run(store, FakeMailer(), composer)
        assert (result.lesson_no, result.skipped) == (3, (1, 2))
        assert composer.asked == [1, 2, 3]
        assert store.read_state().next_lesson_no == 4

    def test_too_many_empty_stretches_in_a_row_is_a_failure(self, store: LessonStore) -> None:
        mailer = FakeMailer()
        composer = Composer(empty=tuple(range(1, MAX_SKIPS + 3)))
        with pytest.raises(DeliveryError, match="hold no teaching"):
            run(store, mailer, composer)
        assert store.read_state() == LearnerState()
        assert "not sent" in mailer.sent[0]["subject"]

    def test_a_state_left_behind_is_repaired_so_nothing_repeats(self, store: LessonStore) -> None:
        # Yesterday's run saved its record but died before saving the state.
        store.record_lesson(lesson(1, DAY))
        assert store.read_state().next_lesson_no == 1
        result = run(store, FakeMailer(), Composer(), today=NEXT_DAY)
        assert result.lesson_no == 2

    def test_a_compose_failure_tells_the_operator_and_does_not_advance(
        self, store: LessonStore
    ) -> None:
        mailer = FakeMailer()
        with pytest.raises(DeliveryError, match="RuntimeError: model unavailable"):
            run(store, mailer, Composer(error=RuntimeError("model unavailable")))
        assert len(mailer.sent) == 1
        assert mailer.sent[0]["subject"] == "Gita lesson not sent on 2026-12-29"
        assert "model unavailable" in mailer.sent[0]["text"]
        assert "position has not moved" in mailer.sent[0]["text"]
        assert store.read_state() == LearnerState()
        assert store.lesson_for(DAY) is None

    def test_a_send_failure_records_nothing_and_does_not_advance(self, store: LessonStore) -> None:
        mailer = FakeMailer(fail_on=(1,))
        with pytest.raises(DeliveryError, match="mail was not sent"):
            run(store, mailer, Composer())
        assert store.lesson_for(DAY) is None
        assert store.read_state() == LearnerState()
        # A later run on the same day tries the same lesson again.
        result = run(store, FakeMailer(), Composer())
        assert (result.outcome, result.lesson_no) == ("sent", 1)

    def test_a_failure_while_saving_says_the_lesson_was_sent(self, tmp_path: Path) -> None:
        class StateWriteFails(LocalObjectStore):
            def write(self, key: str, data: bytes) -> None:
                raise OSError("bucket unavailable")

        store = LessonStore(StateWriteFails(tmp_path))
        mailer = FakeMailer()
        with pytest.raises(DeliveryError, match="lesson 1 was sent but not recorded"):
            run(store, mailer, Composer())
        lesson_mail, notice = mailer.sent
        assert lesson_mail["subject"] == "Lesson 1"
        assert notice["subject"] == "Gita lesson sent on 2026-12-29 but not recorded"
        assert "WAS sent" in notice["text"]
        assert "not sent" not in notice["subject"]
        # The record was saved before the state write failed, so tomorrow repairs itself.
        assert store.lesson_for(DAY) is not None

    def test_a_failure_recording_the_lesson_is_reported_as_sent_too(self, tmp_path: Path) -> None:
        class CreateFails(LocalObjectStore):
            def create(self, key: str, data: bytes) -> None:
                raise OSError("bucket unavailable")

        mailer = FakeMailer()
        with pytest.raises(DeliveryError, match="was sent but not recorded"):
            run(LessonStore(CreateFails(tmp_path)), mailer, Composer())
        assert "WAS sent" in mailer.sent[1]["text"]

    def test_a_dry_run_previews_the_lesson_a_real_run_would_send(self, store: LessonStore) -> None:
        # Yesterday's record was saved but its state write was lost.
        store.record_lesson(lesson(1, DAY))
        result = run(store, FakeMailer(), Composer(), today=NEXT_DAY, dry_run=True)
        assert result.lesson_no == 2
        # The preview repaired nothing on disk; the real run does that.
        assert store.read_state().next_lesson_no == 1
        real = run(store, FakeMailer(), Composer(), today=NEXT_DAY)
        assert real.lesson_no == 2

    def test_a_failed_notice_does_not_hide_the_failure(self, store: LessonStore) -> None:
        mailer = FakeMailer(fail_on=(1, 2))
        with pytest.raises(DeliveryError, match="mail was not sent"):
            run(store, mailer, Composer())

    def test_after_the_last_lesson_nothing_is_sent(self, store: LessonStore) -> None:
        store.write_state(LearnerState(next_lesson_no=4, last_sent_date=DAY))
        mailer = FakeMailer()
        result = run(store, mailer, Composer(), today=NEXT_DAY, total_lessons=3)
        assert (result.outcome, mailer.sent) == ("finished", [])

    def test_a_dry_run_composes_but_sends_and_saves_nothing(
        self, store: LessonStore, tmp_path: Path
    ) -> None:
        mailer, composer = FakeMailer(), Composer(empty=(1,))
        result = run(store, mailer, composer, dry_run=True)
        assert (result.outcome, result.lesson_no, result.skipped) == ("dry_run", 2, (1,))
        assert mailer.sent == []
        assert list(tmp_path.rglob("*.json")) == []

    def test_a_dry_run_failure_sends_no_notice(self, store: LessonStore) -> None:
        mailer = FakeMailer()
        with pytest.raises(DeliveryError):
            run(store, mailer, Composer(error=RuntimeError("x")), dry_run=True)
        assert mailer.sent == []

    def test_a_lesson_for_the_wrong_number_is_refused(self, store: LessonStore) -> None:
        def wrong(number: int, day: date) -> LessonRecord | None:
            return lesson(number + 5, day)

        mailer = FakeMailer()
        with pytest.raises(DeliveryError, match="not the one that was asked for"):
            deliver_once(
                today=DAY,
                store=store,
                total_lessons=181,
                compose=wrong,
                render=render,
                mailer=mailer,
            )
        assert store.read_state() == LearnerState()

    def test_a_record_that_appeared_meanwhile_is_left_alone(self, store: LessonStore) -> None:
        class RacingMailer(FakeMailer):
            def send(self, *, subject: str, text: str, html: str | None = None) -> str:
                store.record_lesson(lesson(99))
                return super().send(subject=subject, text=text, html=html)

        result = run(store, RacingMailer(), Composer())
        assert result.outcome == "sent"
        saved = store.lesson_for(DAY)
        assert saved is not None and saved.lesson_no == 99


class TestMail:
    def test_message_has_both_forms_and_the_headers(self) -> None:
        message = build_message(
            sender="me@example.com",
            recipient="you@example.com",
            subject="Gita lesson 3",
            text="plain body",
            html="<p>html body</p>",
        )
        assert (message["From"], message["To"], message["Subject"]) == (
            "me@example.com",
            "you@example.com",
            "Gita lesson 3",
        )
        assert message["Message-ID"].endswith("@example.com>")
        types = [part.get_content_type() for part in message.walk() if not part.is_multipart()]
        assert types == ["text/plain", "text/html"]

    def test_text_only_message(self) -> None:
        message = build_message(sender="a@b.c", recipient="d@e.f", subject="s", text="t", html=None)
        assert message.get_content_type() == "text/plain"

    def test_mailer_needs_all_three_settings(self) -> None:
        with pytest.raises(ValueError):
            SmtpMailer(sender="a@b.c", recipient="d@e.f", password="")

    @pytest.fixture
    def sleeps(self, monkeypatch: pytest.MonkeyPatch) -> list[float]:
        recorded: list[float] = []
        monkeypatch.setattr(time, "sleep", recorded.append)
        return recorded

    def fake_smtp(
        self, monkeypatch: pytest.MonkeyPatch, *, connect: list[Any], send: Any = None
    ) -> dict[str, Any]:
        """Install a fake SMTP_SSL. ``connect`` lists what each connection attempt does:
        an exception to raise on connecting, "bad-login" to refuse the login, or None."""
        seen: dict[str, Any] = {"connections": 0, "sent": 0, "quit": 0, "closed": 0}

        class FakeSmtp:
            def __init__(self, host: str, port: int, timeout: float, context: Any) -> None:
                seen["connections"] += 1
                seen.update(host=host, port=port, timeout=timeout)
                self.plan = connect.pop(0) if connect else None
                if isinstance(self.plan, Exception):
                    raise self.plan

            def login(self, user: str, password: str) -> None:
                if self.plan == "bad-login":
                    raise smtplib.SMTPAuthenticationError(535, b"refused secret-password")
                if self.plan == "login-drops":
                    raise smtplib.SMTPServerDisconnected("dropped")
                seen.update(user=user, password=password)

            def send_message(self, message: Any) -> None:
                seen["sent"] += 1
                if isinstance(send, Exception):
                    raise send
                seen.update(subject=message["Subject"], to=message["To"])

            def quit(self) -> None:
                seen["quit"] += 1

            def close(self) -> None:
                seen["closed"] += 1

        monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
        return seen

    def mailer(self) -> SmtpMailer:
        return SmtpMailer(
            sender="me@example.com", recipient="you@example.com", password="secret-password"
        )

    def test_logs_in_and_sends_over_ssl(
        self, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
    ) -> None:
        seen = self.fake_smtp(monkeypatch, connect=[None])
        message_id = self.mailer().send(subject="Gita lesson 3", text="body", html="<p>body</p>")
        assert message_id.startswith("<") and message_id.endswith("@example.com>")
        assert (seen["host"], seen["port"], seen["timeout"]) == (
            "smtp.gmail.com",
            465,
            mail_module.TIMEOUT_S,
        )
        assert (seen["user"], seen["subject"], seen["to"]) == (
            "me@example.com",
            "Gita lesson 3",
            "you@example.com",
        )
        assert (seen["connections"], seen["sent"], seen["quit"], sleeps) == (1, 1, 1, [])

    def test_a_brief_connection_failure_is_retried_with_backoff(
        self, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
    ) -> None:
        seen = self.fake_smtp(monkeypatch, connect=[TimeoutError("timed out"), "login-drops", None])
        self.mailer().send(subject="s", text="t")
        assert (seen["connections"], seen["sent"]) == (3, 1)
        assert sleeps == [5, 10]
        assert seen["closed"] == 1

    def test_gives_up_connecting_after_the_last_attempt(
        self, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
    ) -> None:
        seen = self.fake_smtp(monkeypatch, connect=[TimeoutError()] * 5)
        with pytest.raises(MailError, match="mail was not sent .TimeoutError."):
            self.mailer().send(subject="s", text="t")
        assert (seen["connections"], seen["sent"]) == (mail_module.CONNECT_ATTEMPTS, 0)

    def test_a_refused_password_is_not_retried_and_leaks_nothing(
        self, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
    ) -> None:
        seen = self.fake_smtp(monkeypatch, connect=["bad-login", None])
        with pytest.raises(MailError) as raised:
            self.mailer().send(subject="s", text="t")
        assert "secret-password" not in str(raised.value)
        assert raised.value.__cause__ is None
        assert (seen["connections"], seen["sent"], sleeps) == (1, 0, [])

    def test_a_failure_while_handing_over_the_message_is_never_retried(
        self, monkeypatch: pytest.MonkeyPatch, sleeps: list[float]
    ) -> None:
        # The server may or may not have accepted it; a second try could send it twice.
        seen = self.fake_smtp(
            monkeypatch, connect=[None, None], send=smtplib.SMTPServerDisconnected("dropped")
        )
        with pytest.raises(MailError, match="mail may not have been sent"):
            self.mailer().send(subject="s", text="t")
        assert (seen["connections"], seen["sent"], seen["quit"], sleeps) == (1, 1, 1, [])


WELCOME = (
    "Welcome to the invented lessons\n\nHello from {teacher}.\n\n## How it works\n\nA <plain> line."
)


class TestWelcome:
    def rendered(self) -> Rendered:
        return render_welcome(WELCOME, teacher="Sri Test Teacher")

    def test_the_first_line_is_the_subject_and_headings_are_marked(self) -> None:
        rendered = self.rendered()
        assert rendered.subject == "Welcome to the invented lessons"
        assert rendered.text == (
            "Hello from Sri Test Teacher.\n\nHow it works\n============\n\nA <plain> line.\n"
        )
        assert rendered.html is not None
        assert ">How it works</h2>" in rendered.html
        assert "<p>A &lt;plain&gt; line.</p>" in rendered.html

    def test_a_value_the_text_names_but_nobody_set_is_refused(self) -> None:
        with pytest.raises(WelcomeError, match="not set"):
            render_welcome("Subject\n\nHello {nobody}.")

    def test_a_subject_with_no_body_is_refused(self) -> None:
        with pytest.raises(WelcomeError, match="at least one paragraph"):
            render_welcome("Only a subject")

    def test_it_is_sent_once_and_never_again(self, tmp_path: Path) -> None:
        store, mailer = LocalObjectStore(tmp_path), FakeMailer()
        first = send_welcome(store=store, mailer=mailer, rendered=self.rendered(), today=DAY)
        again = send_welcome(store=store, mailer=mailer, rendered=self.rendered(), today=NEXT_DAY)
        assert (first, again) == ("sent", "already_sent")
        assert [m["subject"] for m in mailer.sent] == ["Welcome to the invented lessons"]
        assert b"2026-12-29" in (store.read(WELCOME_KEY) or b"")

    def test_a_dry_run_sends_and_records_nothing(self, tmp_path: Path) -> None:
        store, mailer = LocalObjectStore(tmp_path), FakeMailer()
        outcome = send_welcome(
            store=store, mailer=mailer, rendered=self.rendered(), today=DAY, dry_run=True
        )
        assert outcome == "dry_run"
        assert mailer.sent == [] and store.read(WELCOME_KEY) is None

    def test_a_send_that_fails_is_never_retried_by_itself(self, tmp_path: Path) -> None:
        store, mailer = LocalObjectStore(tmp_path), FakeMailer(fail_on=(1,))
        with pytest.raises(MailError):
            send_welcome(store=store, mailer=mailer, rendered=self.rendered(), today=DAY)
        # The claim stays, so a retry cannot send a second copy of a message that
        # may have gone; a person looks, and deletes the record to try again.
        again = send_welcome(store=store, mailer=mailer, rendered=self.rendered(), today=DAY)
        assert again == "unconfirmed"
        assert len(mailer.sent) == 1

    def test_the_record_is_claimed_before_the_message_goes(self, tmp_path: Path) -> None:
        store = LocalObjectStore(tmp_path)
        seen: list[bytes | None] = []

        class Watching(FakeMailer):
            def send(self, *, subject: str, text: str, html: str | None = None) -> str:
                seen.append(store.read(WELCOME_KEY))
                return super().send(subject=subject, text=text, html=html)

        send_welcome(store=store, mailer=Watching(), rendered=self.rendered(), today=DAY)
        assert seen[0] is not None and b"sending" in seen[0]
        assert b'"state": "sent"' in (store.read(WELCOME_KEY) or b"")

    def test_a_run_that_loses_the_claim_sends_nothing(self, tmp_path: Path) -> None:
        class Raced(LocalObjectStore):
            def read(self, key: str) -> bytes | None:
                return None if not getattr(self, "claimed", False) else super().read(key)

            def create(self, key: str, data: bytes) -> None:
                super().write(key, b'{"state": "sent"}')
                self.claimed = True
                raise AlreadyExists(key)

        mailer = FakeMailer()
        outcome = send_welcome(
            store=Raced(tmp_path), mailer=mailer, rendered=self.rendered(), today=DAY
        )
        assert outcome == "already_sent" and mailer.sent == []


def test_no_body_line_travels_as_a_bare_from_line() -> None:
    text = "Shravanam\n\nFrom Chaganti garu\n\nHe says an invented thing.\n"
    message = build_message(
        sender="sender@example.com",
        recipient="learner@example.com",
        subject="s",
        text=text,
        html=None,
    )
    wire = message.as_bytes().decode("ascii")
    body = wire.split("\n\n", 1)[1]
    assert not any(line.startswith("From ") for line in body.splitlines())
    # The reader still gets exactly what was written.
    assert message.get_content() == text
