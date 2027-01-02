"""`gita deliver`: the daily run, the welcome, sending again, reviewers, feedback
(with the daily run and by itself every hour), the owner's weekly summary, and a
reminder to a reviewer when she asks for one."""

import argparse
import os
from collections.abc import Callable
from datetime import date
from pathlib import Path

from gita.cli.setup import PACK_DIR, NoMailer, TalkSetup, _today, sequence_path
from gita.deliver.feedback import FeedbackSummary, ImapInbox, Inbox, collect_feedback
from gita.deliver.followup import (
    FollowupError,
    ReminderUnconfirmed,
    find_reviewer,
    send_reminder,
    send_weekly_summary,
)
from gita.deliver.mail import Mailer, SmtpMailer
from gita.deliver.recipients import Recipient, read_recipients
from gita.deliver.reviewers import send_to_reviewers
from gita.deliver.run import DeliveryError, Rendered, deliver_once, notify_failure
from gita.deliver.store import LessonStore, LocalObjectStore, ObjectStore, gcs_store, sync_down
from gita.deliver.welcome import WELCOME_KEY, render_welcome, send_welcome
from gita.ingest.pipeline import read_manifest
from gita.models import LessonRecord
from gita.sequence.group import read_sequence


def _open_imap() -> Inbox:
    return ImapInbox(
        address=os.environ["GITA_SENDER_EMAIL"], password=os.environ["GITA_SMTP_PASSWORD"]
    )


def _collect_feedback(
    objects: ObjectStore,
    mailer: Mailer,
    today: date,
    open_inbox: Callable[[], Inbox],
    then: str = "the lesson goes on",
) -> FeedbackSummary | None:
    """File replies from the learner and the reviewers. Never holds up the lesson.

    Returns what was done, or ``None`` if the mailbox could not be read at all.
    """
    try:
        owner = os.environ["GITA_LEARNER_EMAIL"].strip().lower()
        people = {r.email: r.shown_as for r in read_recipients(objects)}
        people[owner] = "the learner"
        inbox = open_inbox()
        try:
            summary = collect_feedback(
                inbox=inbox, store=objects, people=people, owner=owner, notify=mailer, today=today
            )
        finally:
            inbox.close()
    except Exception as error:
        print(f"deliver: feedback was not collected ({type(error).__name__}); {then}")
        return None
    print(
        f"deliver: feedback: {summary.stored} stored, {summary.ignored} from others left "
        f"alone, {summary.failed} failed"
        + (f", {summary.left_for_later} left for tomorrow" if summary.left_for_later else "")
        + (
            f"; {summary.unconfirmed} acknowledgement(s) begun earlier may not have gone"
            if summary.unconfirmed
            else ""
        )
    )
    return summary


def _reviewers(objects: ObjectStore) -> list[Recipient]:
    """The registered reviewers, without the learner and the sending account.

    The learner already has the lesson and the sender must not mail itself. The list
    is checked here as well as when someone is added, because whoever adds a reviewer
    may not have these addresses set on their machine.
    """
    own = {
        os.environ.get(name, "").strip().lower()
        for name in ("GITA_LEARNER_EMAIL", "GITA_SENDER_EMAIL")
    }
    return [r for r in read_recipients(objects) if r.email not in own]


def _weekly_summary(objects: ObjectStore, mailer: Mailer, today: date) -> None:
    """On a Sunday, tell the owner who replied this week. Never affects the lesson."""
    try:
        outcome = send_weekly_summary(
            store=objects, mailer=mailer, reviewers=_reviewers(objects), today=today
        )
    except Exception as error:
        print(f"deliver: the weekly summary was not sent ({type(error).__name__})")
        return
    if outcome not in ("not_sunday", "no_reviewers"):
        print(f"deliver: weekly summary: {outcome}")


def _reviewer_mailer(address: str) -> Mailer:
    return SmtpMailer(
        sender=os.environ["GITA_SENDER_EMAIL"],
        recipient=address,
        password=os.environ["GITA_SMTP_PASSWORD"],
    )


def _send_to_reviewers(
    args: argparse.Namespace,
    objects: ObjectStore,
    mailer: Mailer,
    lesson: Rendered,
    setup: TalkSetup,
    today: date,
) -> None:
    """Send the lesson on to reviewers. The learner's lesson is already sent and saved."""
    try:
        reviewers = _reviewers(objects)
        if not reviewers:
            return
        note = (args.pack_dir / "reviewer_note.txt").read_text(encoding="utf-8")
        banner = (args.pack_dir / "reviewer_banner.txt").read_text(encoding="utf-8")
        welcome = render_welcome(
            (args.pack_dir / "welcome.txt").read_text(encoding="utf-8").rstrip()
            + "\n\n## Giving feedback\n\n"
            + note,
            teacher=setup.manifest.teacher,
            honorific=setup.manifest.teacher_honorific,
            total_lessons=str(len(setup.sequence.lessons)),
        )
        problems = send_to_reviewers(
            store=objects,
            reviewers=reviewers,
            mailer_for=_reviewer_mailer,
            lesson=lesson,
            welcome=welcome,
            note=note,
            today=today,
            banner=banner,
        )
    except Exception as error:
        problems = [f"the reviewers' lesson could not be prepared ({type(error).__name__})"]
        print(f"deliver: reviewers: none reached; {problems[0]}")
    else:
        print(f"deliver: reviewers: {len(reviewers) - len(problems)} of {len(reviewers)} reached")
    if problems:
        try:
            mailer.send(
                subject=f"Gita lesson on {today.isoformat()}: a reviewer was not reached",
                text="Your own lesson was sent as usual.\n\nNot reached:\n"
                + "\n".join(f"- {problem}" for problem in problems)
                + "\n\nThey are not tried again today.",
            )
        except Exception:
            print("deliver: the notice about reviewers could not be sent")


def _deliver(
    args: argparse.Namespace,
    open_bucket: Callable[[str], ObjectStore] = gcs_store,
    open_inbox: Callable[[], Inbox] = _open_imap,
) -> int:
    """Send today's lesson once. With --dry-run, compose it and send or save nothing."""
    env = os.environ
    project = args.project or env.get("GCP_PROJECT_ID", "")
    bucket = args.bucket or env.get("GITA_BUCKET", "")
    needed = {"--project or GCP_PROJECT_ID": project}
    if not args.store_dir:
        needed["--bucket or GITA_BUCKET (or --store-dir)"] = bucket
    if not args.dry_run:
        needed["GITA_LEARNER_EMAIL"] = env.get("GITA_LEARNER_EMAIL", "")
        needed["GITA_SENDER_EMAIL"] = env.get("GITA_SENDER_EMAIL", "")
        needed["GITA_SMTP_PASSWORD"] = env.get("GITA_SMTP_PASSWORD", "")
    missing = [name for name, value in needed.items() if not value]
    if missing:
        print("deliver: not configured: " + "; ".join(missing))
        return 2

    # The mailer comes first, so that a failure while fetching or loading data can
    # still be reported to the operator (M-3).
    mailer: Mailer = (
        NoMailer()
        if args.dry_run
        else SmtpMailer(
            sender=env["GITA_SENDER_EMAIL"],
            recipient=env["GITA_LEARNER_EMAIL"],
            password=env["GITA_SMTP_PASSWORD"],
        )
    )
    if args.welcome:
        return _welcome(args, mailer, bucket, open_bucket)
    if args.remind is not None:
        return _remind(args, mailer, bucket, open_bucket, open_inbox)
    if args.collect:
        return _collect_only(args, mailer, bucket, open_bucket, open_inbox)
    # Until the configured date is known, a failure notice is dated by the machine's
    # clock. Everything from here on that can fail is inside the reporting below.
    today = date.today()
    opened: list[ObjectStore] = []
    try:
        try:
            today = _today(env.get("GITA_TIMEZONE", "America/New_York"), args.date)
            manifest = read_manifest(args.pack_dir / "manifest.json")
            objects: ObjectStore
            if args.store_dir:
                objects = LocalObjectStore(args.store_dir)
                opened.append(objects)
            else:
                objects = open_bucket(bucket)
                opened.append(objects)
                fetched = sync_down(objects, args.data_dir)
                print(f"deliver: {fetched} data files fetched from the bucket")
            setup = TalkSetup(args.pack_dir, args.data_dir, manifest, project)
        except Exception as error:
            problem = f"could not prepare the run ({type(error).__name__}: {error})"
            if not args.dry_run:
                notify_failure(mailer, today, problem)
            print(f"deliver: FAILED for {today}: {problem}")
            if opened and not args.dry_run and args.resend is None:
                # No lesson today, but replies are still filed, so the summary is whole.
                _collect_feedback(opened[0], mailer, today, open_inbox)
            return 1
        if args.resend is not None:
            return _resend(args.resend, today, setup, mailer, dry_run=args.dry_run)
        if not args.dry_run:
            _collect_feedback(objects, mailer, today, open_inbox)
        return _lesson(args, objects, mailer, setup, today)
    finally:
        # Once the date and the store are known, the owner's Sunday summary goes
        # whatever became of the lesson. It comes last, so it can never hold the
        # lesson up.
        if opened and not args.dry_run and args.resend is None:
            _weekly_summary(opened[0], mailer, today)


def _lesson(
    args: argparse.Namespace, objects: ObjectStore, mailer: Mailer, setup: TalkSetup, today: date
) -> int:
    """Send the day's lesson once, then send it on to reviewers."""
    printed: list[str] = []
    sent_as: list[Rendered] = []

    def render(record: LessonRecord) -> Rendered:
        rendered = setup.rendered(record)
        printed.append(rendered.text)
        sent_as.append(rendered)
        return rendered

    try:
        result = deliver_once(
            today=today,
            store=LessonStore(objects),
            total_lessons=len(setup.sequence.lessons),
            compose=setup.compose,
            render=render,
            mailer=mailer,
            dry_run=args.dry_run,
        )
    except DeliveryError as error:
        print(f"deliver: FAILED for {today}: {error}")
        return 1
    skipped = f", skipped {list(result.skipped)}" if result.skipped else ""
    print(f"deliver: {today}: {result.outcome}, lesson {result.lesson_no}{skipped}")
    if result.outcome == "sent" and sent_as:
        _send_to_reviewers(args, objects, mailer, sent_as[-1], setup, today)
    if args.dry_run and printed:
        print()
        print(printed[-1])
    return 0


def _resend(number: int, today: date, setup: TalkSetup, mailer: Mailer, *, dry_run: bool) -> int:
    """Compose a lesson again and email it, outside the daily sequence.

    For looking at a lesson after the prompts or the layout have changed. Nothing is
    recorded and the position does not move, so the record of what was first sent on
    its day stays as it was (M-10), and the daily run is unaffected.
    """
    try:
        if not 1 <= number <= len(setup.sequence.lessons):
            raise ValueError(f"there is no lesson {number}")
        record = setup.compose(number, today)
        if record is None:
            print(f"deliver: lesson {number} holds no teaching; nothing to send again")
            return 0
        rendered = setup.rendered(record)
        subject_line = f"{rendered.subject} (sent again)"
        if dry_run:
            print(f"deliver: lesson {number} composed again; a dry run sends nothing\n")
            print(f"Subject: {subject_line}\n\n{rendered.text}")
            return 0
        mailer.send(subject=subject_line, text=rendered.text, html=rendered.html)
    except Exception as error:
        print(f"deliver: sending lesson {number} again FAILED ({type(error).__name__}: {error})")
        return 1
    print(f"deliver: lesson {number} sent again; nothing recorded, position unchanged")
    return 0


def _collect_only(
    args: argparse.Namespace,
    mailer: Mailer,
    bucket: str,
    open_bucket: Callable[[str], ObjectStore],
    open_inbox: Callable[[], Inbox],
) -> int:
    """Read the mailbox and file what has arrived. No lesson, no summary.

    This is the hourly run. It fetches no data and composes nothing, so it is quick
    and calls no model. With --dry-run it does nothing, because reading the mailbox
    marks messages as read.
    """
    if args.dry_run:
        print("deliver: a dry run does not read the mailbox; nothing collected")
        return 0
    try:
        today = _today(os.environ.get("GITA_TIMEZONE", "America/New_York"), args.date)
        objects: ObjectStore = (
            LocalObjectStore(args.store_dir) if args.store_dir else open_bucket(bucket)
        )
    except Exception as error:
        print(f"deliver: feedback was not collected ({type(error).__name__})")
        return 1
    collected = _collect_feedback(objects, mailer, today, open_inbox, then="it is tried again")
    return 0 if collected is not None and not collected.failed else 1


def _remind(
    args: argparse.Namespace,
    mailer: Mailer,
    bucket: str,
    open_bucket: Callable[[str], ObjectStore],
    open_inbox: Callable[[], Inbox],
) -> int:
    """Send one reviewer a reminder, because the owner asked. No lesson is composed.

    Before a real reminder the mailbox is read, as in the daily run, so that a reply
    which arrived since the morning holds the reminder back. If the mailbox cannot
    be read through, nothing is sent. With --dry-run, print the email and whether it
    would be allowed today; the mailbox is not touched.
    """
    try:
        today = _today(os.environ.get("GITA_TIMEZONE", "America/New_York"), args.date)
        objects: ObjectStore = (
            LocalObjectStore(args.store_dir) if args.store_dir else open_bucket(bucket)
        )
        reviewers = _reviewers(objects)
        find_reviewer(reviewers, args.remind)
        if not args.dry_run:
            collected = _collect_feedback(
                objects, mailer, today, open_inbox, then="no reminder is sent"
            )
            if collected is None or collected.failed or collected.left_for_later:
                raise FollowupError(
                    "new replies in the mailbox could not all be checked, so it is "
                    "not known whether they have replied; try again later"
                )
        reminder = send_reminder(
            store=objects,
            reviewers=reviewers,
            who=args.remind,
            text=(args.pack_dir / "reviewer_reminder.txt").read_text(encoding="utf-8"),
            mailer_for=_reviewer_mailer,
            today=today,
            dry_run=args.dry_run,
        )
    except FollowupError as error:
        print(f"deliver: no reminder sent: {error}")
        return 1
    except ReminderUnconfirmed as error:
        print(f"deliver: {error}")
        return 1
    except Exception as error:
        print(f"deliver: no reminder sent: it FAILED ({type(error).__name__}: {error})")
        return 1
    if args.dry_run:
        verdict = "would be allowed" if reminder.allowed else f"would be refused: {reminder.reason}"
        print(f"deliver: a reminder to {reminder.name} {verdict}; a dry run sends nothing")
        print("deliver: new replies in the mailbox were not checked on this dry run\n")
        print(f"Subject: {reminder.subject}\n\n{reminder.text}")
        return 0
    if not reminder.sent:
        print(f"deliver: no reminder sent to {reminder.name}: {reminder.reason}")
        return 1
    print(f"deliver: reminder sent to {reminder.name}; recorded on {today}")
    return 0


def _welcome(
    args: argparse.Namespace,
    mailer: Mailer,
    bucket: str,
    open_bucket: Callable[[str], ObjectStore],
) -> int:
    """Send the one-time welcome. With --dry-run, print it and send or save nothing."""
    try:
        today = _today(os.environ.get("GITA_TIMEZONE", "America/New_York"), args.date)
        manifest = read_manifest(args.pack_dir / "manifest.json")
        sequence = read_sequence(sequence_path(args.pack_dir))
        rendered = render_welcome(
            (args.pack_dir / "welcome.txt").read_text(encoding="utf-8"),
            teacher=manifest.teacher,
            honorific=manifest.teacher_honorific,
            total_lessons=str(len(sequence.lessons)),
        )
        objects: ObjectStore = (
            LocalObjectStore(args.store_dir) if args.store_dir else open_bucket(bucket)
        )
        outcome = send_welcome(
            store=objects, mailer=mailer, rendered=rendered, today=today, dry_run=args.dry_run
        )
    except Exception as error:
        print(f"deliver: the welcome FAILED ({type(error).__name__}: {error})")
        return 1
    print(f"deliver: welcome: {outcome} (recorded as {WELCOME_KEY})")
    if outcome == "unconfirmed":
        print(
            "deliver: an earlier run began sending the welcome and did not confirm it. "
            f"Check the inbox; to send it again, delete {WELCOME_KEY} from the store."
        )
        return 1
    if args.dry_run:
        print()
        print(f"Subject: {rendered.subject}")
        print()
        print(rendered.text)
    return 0


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    deliver = commands.add_parser(
        "deliver", help="send today's lesson once (the daily job); --dry-run sends nothing"
    )
    deliver.add_argument("--pack-dir", type=Path, default=PACK_DIR)
    deliver.add_argument("--project", default="", help="Google Cloud project (or GCP_PROJECT_ID)")
    deliver.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
    deliver.add_argument(
        "--store-dir", type=Path, default=None, help="keep state and records in a folder instead"
    )
    deliver.add_argument(
        "--date", default=None, help="YYYY-MM-DD; default is today in GITA_TIMEZONE"
    )
    deliver.add_argument(
        "--dry-run", action="store_true", help="compose and print; send and save nothing"
    )
    deliver.add_argument(
        "--resend",
        type=int,
        default=None,
        metavar="LESSON_NO",
        help="compose that lesson again and email it; records nothing, moves nothing",
    )
    deliver.add_argument(
        "--welcome",
        action="store_true",
        help="send the one-time welcome instead of a lesson; it is never sent twice",
    )
    deliver.add_argument(
        "--remind",
        default=None,
        metavar="WHO",
        help="send one reviewer (a registered name or address) a gentle reminder instead "
        "of a lesson; the mailbox is read first, and it is refused if they replied or "
        "were reminded in the last 14 days",
    )
    deliver.add_argument(
        "--collect",
        action="store_true",
        help="only read the mailbox and file replies (the hourly run); no lesson is sent",
    )
    deliver.set_defaults(run=_deliver)
