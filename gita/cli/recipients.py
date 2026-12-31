"""`gita recipients`: add, remove or list the reviewers."""

import argparse
import os
from pathlib import Path

from gita.cli.setup import _open_store, _today
from gita.deliver.recipients import (
    RecipientError,
    add_recipient,
    masked,
    read_recipients,
    remove_recipient,
)


def _recipients(args: argparse.Namespace) -> int:
    """Add, remove or list reviewers. The list lives in the private store only."""
    objects = _open_store(args)
    if objects is None:
        print("recipients: set --bucket, GITA_BUCKET or --store-dir")
        return 2
    env = os.environ
    try:
        if args.recipients_command == "add":
            added = add_recipient(
                objects,
                args.email,
                args.name,
                _today(env.get("GITA_TIMEZONE", "America/New_York"), None),
                not_allowed=(env.get("GITA_LEARNER_EMAIL", ""), env.get("GITA_SENDER_EMAIL", "")),
            )
            print(f"recipients: added {added.shown_as} ({masked(added.email)})")
        elif args.recipients_command == "remove":
            removed = remove_recipient(objects, args.email)
            print(f"recipients: removed {removed.shown_as} ({masked(removed.email)})")
        else:
            reviewers = read_recipients(objects)
            print(f"recipients: {len(reviewers)} reviewer(s)")
            for reviewer in reviewers:
                name = reviewer.name or "(no name)"
                print(f"  {name}  {masked(reviewer.email)}  {reviewer.role}  {reviewer.added_on}")
    except RecipientError as error:
        print(f"recipients: {error}")
        return 1
    return 0


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    recipients = commands.add_parser(
        "recipients", help="the reviewers who also receive each lesson (kept privately)"
    )
    recipient_commands = recipients.add_subparsers(
        dest="recipients_command", metavar="<action>", required=True
    )
    for action, text in (
        ("add", "register a reviewer"),
        ("remove", "stop sending to a reviewer"),
        ("list", "show who is registered, with addresses masked"),
    ):
        sub = recipient_commands.add_parser(action, help=text)
        sub.add_argument("--bucket", default="", help="private bucket (or GITA_BUCKET)")
        sub.add_argument("--store-dir", type=Path, default=None, help="use a folder instead")
        if action != "list":
            sub.add_argument("email")
        if action == "add":
            sub.add_argument("--name", default="", help="how to refer to them in notes to you")
        sub.set_defaults(run=_recipients)
