"""The `gita` command: assembles the parser from the command groups and runs one."""

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path

from gita import __version__
from gita.cli import (
    canon,
    deliver,
    evals,
    explain,
    feedback,
    ingest,
    lesson,
    models,
    recipients,
    retrieval,
    sequence,
)
from gita.cli.setup import DATA_DIR


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gita",
        description="One short Bhagavad Gita lesson by email each morning.",
    )
    parser.add_argument("--version", action="version", version=f"gita {__version__}")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DATA_DIR,
        help="private working folder, never committed (default: data)",
    )
    commands = parser.add_subparsers(dest="command", metavar="<command>")

    # The order here is the order of the commands in `gita --help`.
    canon.add_parser(commands)
    ingest.add_parser(commands)
    retrieval.add_parser(commands)
    lesson.add_parser(commands)
    deliver.add_parser(commands)
    recipients.add_parser(commands)
    feedback.add_parser(commands)
    models.add_parser(commands)
    evals.add_parser(commands)
    sequence.add_parser(commands)
    explain.add_parser(commands)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    run = args.run
    result: int = run(args)
    return result
