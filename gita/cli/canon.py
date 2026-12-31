"""`gita canon`: build the verse snapshot and print verses from it."""

import argparse

from gita.canon import CHAPTERS, build_snapshot, fetch_source, read_snapshot
from gita.canon.loader import DEFAULT_TRANSLATOR, write_snapshot
from gita.cli.setup import canon_snapshot_path, canon_source_dir
from gita.models import VerseRef


def _canon_build(args: argparse.Namespace) -> int:
    source_dir = canon_source_dir(args.data_dir)
    fetch_source(source_dir)
    snapshot = build_snapshot(source_dir, translator=args.translator)
    path = canon_snapshot_path(args.data_dir)
    write_snapshot(snapshot, path)
    print(f"canon: {len(snapshot.verses)} verses, translation by {snapshot.translator}")
    print(f"canon: pinned at {snapshot.canon_commit[:7]}, written to {path}")
    return 0


def _canon_show(args: argparse.Namespace) -> int:
    snapshot = read_snapshot(canon_snapshot_path(args.data_dir))
    for text in args.refs:
        ref = VerseRef.parse(text)
        verse = snapshot.get(ref)
        chapter = CHAPTERS[ref.chapter - 1]
        print(f"Chapter {ref.chapter}, {chapter.name} ({chapter.meaning}) - verse {ref.verse}")
        print()
        print(verse.sanskrit.strip())
        print()
        print(verse.transliteration.strip())
        print()
        print(verse.translation)
        print(f"  - {verse.translator}")
        print()
        print("-" * 60)
    return 0


def add_parser(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    canon = commands.add_parser("canon", help="the verses, from the pinned public dataset")
    canon_commands = canon.add_subparsers(dest="canon_command", metavar="<action>", required=True)

    build = canon_commands.add_parser("build", help="download the pinned canon and build it")
    build.add_argument("--translator", default=DEFAULT_TRANSLATOR)
    build.set_defaults(run=_canon_build)

    show = canon_commands.add_parser("show", help="print verses, e.g. gita canon show 2.47")
    show.add_argument("refs", nargs="+", metavar="CHAPTER.VERSE")
    show.set_defaults(run=_canon_show)
