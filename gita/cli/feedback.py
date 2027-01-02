"""`gita feedback`: read the stored replies, and mark one as dealt with."""

import argparse
import os
from pathlib import Path

from gita.cli.setup import _open_store, _today
from gita.deliver.triage import TriageError, describe, mark_handled, read_filed, sent_lessons


def _feedback(args: argparse.Namespace) -> int:
    """List replies or mark one as dealt with. Never changes a lesson or a prompt."""
    objects = _open_store(args)
    if objects is None:
        print("feedback: set --bucket, GITA_BUCKET or --store-dir")
        return 2
    if args.feedback_command == "done":
        try:
            today = _today(os.environ.get("GITA_TIMEZONE", "America/New_York"), None)
            reply = mark_handled(objects, args.name, args.note, today)
        except TriageError as error:
            print(f"feedback: {error}")
            return 1
        print(f"feedback: {reply.short} marked as dealt with on {today.isoformat()}")
        return 0
    replies, unreadable = read_filed(objects)
    shown = replies if args.all else [r for r in replies if r.handled_on is None]
    print(
        f"feedback: {len(shown)} to show ({len(replies)} stored, "
        f"{sum(1 for r in replies if r.handled_on is None)} new)"
        + (f"; {unreadable} could not be read" if unreadable else "")
    )
    lessons = sent_lessons(objects) if shown else {}
    for reply in shown:
        print()
        print(describe(reply, lessons))
    return 0


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    feedback = commands.add_parser(
        "feedback", help="read the replies people have sent, and mark one as dealt with"
    )
    actions = feedback.add_subparsers(dest="feedback_command", metavar="<action>", required=True)
    listing = actions.add_parser("list", help="show replies not yet dealt with; prints their words")
    listing.add_argument("--all", action="store_true", help="show those dealt with as well")
    done = actions.add_parser("done", help="record that a reply has been dealt with")
    done.add_argument("name", metavar="NAME", help="the reply's short name from the list")
    done.add_argument("--note", required=True, help="a few words on what was done about it")
    for parser in (listing, done):
        parser.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
        parser.add_argument("--store-dir", type=Path, default=None, help="use a folder instead")
    feedback.set_defaults(run=_feedback)
