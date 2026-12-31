"""`gita deliver`: the daily run, the welcome, sending again, reviewers, and feedback."""

import argparse
import os
from collections.abc import Callable
from datetime import date
from pathlib import Path

from gita.cli.setup import PACK_DIR, NoMailer, TalkSetup, _today, sequence_path
from gita.deliver.feedback import ImapInbox, Inbox, collect_feedback
from gita.deliver.mail import Mailer, SmtpMailer
from gita.deliver.recipients import read_recipients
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
    objects: ObjectStore, mailer: Mailer, today: date, open_inbox: Callable[[], Inbox]
) -> None:
    """File replies from the learner and the reviewers. Never holds up the lesson."""
    try:
        owner = os.environ["GITA_LEARNER_EMAIL"].strip().lower()
        people = {r.email: r.shown_as for r in read_recipients(objects)}
        people[owner] = "the learner"
        inbox = open_inbox()
        try:
            summary = collect_feedback(
                inbox=inbox, store=objects, people=people, owner=owner, forward=mailer, today=today
            )
        finally:
            inbox.close()
    except Exception as error:
        print(f"deliver: feedback was not collected ({type(error).__name__}); the lesson goes on")
        return
    print(
        f"deliver: feedback: {summary.stored} stored, {summary.ignored} from others left "
        f"alone, {summary.failed} failed"
        + (f", {summary.left_for_later} left for tomorrow" if summary.left_for_later else "")
    )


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
        # The learner already has the lesson and the sender must not mail itself. The
        # list is checked here as well as when someone is added, because whoever adds
        # a reviewer may not have these addresses set on their machine.
        own = {
            os.environ.get(name, "").strip().lower()
            for name in ("GITA_LEARNER_EMAIL", "GITA_SENDER_EMAIL")
        }
        reviewers = [r for r in read_recipients(objects) if r.email not in own]
        if not reviewers:
            return
        note = (args.pack_dir / "reviewer_note.txt").read_text(encoding="utf-8")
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
    # Until the configured date is known, a failure notice is dated by the machine's
    # clock. Everything from here on that can fail is inside the reporting below.
    today = date.today()
    try:
        today = _today(env.get("GITA_TIMEZONE", "America/New_York"), args.date)
        manifest = read_manifest(args.pack_dir / "manifest.json")
        objects: ObjectStore
        if args.store_dir:
            objects = LocalObjectStore(args.store_dir)
        else:
            objects = open_bucket(bucket)
            fetched = sync_down(objects, args.data_dir)
            print(f"deliver: {fetched} data files fetched from the bucket")
        setup = TalkSetup(args.pack_dir, args.data_dir, manifest, project)
    except Exception as error:
        problem = f"could not prepare the run ({type(error).__name__}: {error})"
        if not args.dry_run:
            notify_failure(mailer, today, problem)
        print(f"deliver: FAILED for {today}: {problem}")
        return 1
    if args.resend is not None:
        return _resend(args.resend, today, setup, mailer, dry_run=args.dry_run)
    printed: list[str] = []
    sent_as: list[Rendered] = []

    def render(record: LessonRecord) -> Rendered:
        rendered = setup.rendered(record)
        printed.append(rendered.text)
        sent_as.append(rendered)
        return rendered

    if not args.dry_run:
        _collect_feedback(objects, mailer, today, open_inbox)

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
    deliver.set_defaults(run=_deliver)
